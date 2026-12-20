package dev.minepanel.auth;

import dev.minepanel.auth.common.AuthApi;
import dev.minepanel.auth.common.AuthConfig;
import dev.minepanel.auth.common.Wire;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.fabricmc.fabric.api.event.player.AttackBlockCallback;
import net.fabricmc.fabric.api.event.player.AttackEntityCallback;
import net.fabricmc.fabric.api.event.player.PlayerBlockBreakEvents;
import net.fabricmc.fabric.api.event.player.UseBlockCallback;
import net.fabricmc.fabric.api.event.player.UseItemCallback;
import net.fabricmc.fabric.api.message.v1.ServerMessageEvents;
import net.fabricmc.fabric.api.networking.v1.PacketByteBufs;
import net.fabricmc.fabric.api.networking.v1.ServerPlayConnectionEvents;
import net.fabricmc.fabric.api.networking.v1.ServerPlayNetworking;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.InteractionResultHolder;

public final class MinePanelServer {
    private final ConcurrentMap<UUID, Pending> pending = new ConcurrentHashMap<>();
    private final ScheduledExecutorService timer = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "minepanel-timeouts");
        t.setDaemon(true);
        return t;
    });
    private AuthApi api;

    private static final class Pending {
        final double x, y, z;
        final boolean wasInvulnerable;
        volatile String challenge;
        final AtomicBoolean verifying = new AtomicBoolean();

        Pending(double x, double y, double z, boolean wasInvulnerable) {
            this.x = x;
            this.y = y;
            this.z = z;
            this.wasInvulnerable = wasInvulnerable;
        }
    }

    public void initialize() {
        this.api = new AuthApi(AuthConfig.load());

        ServerPlayConnectionEvents.JOIN.register((handler, sender, server) -> {
            ServerPlayer player = handler.player;
            UUID uuid = player.getUUID();
            Pending state = new Pending(player.getX(), player.getY(), player.getZ(), player.isInvulnerable());
            pending.put(uuid, state);
            player.setInvulnerable(true);

            timer.schedule(() -> server.execute(() -> {
                if (pending.get(uuid) == state && !ServerPlayNetworking.canSend(player, MinePanelAuth.PROMPT_ID)) {
                    pending.remove(uuid, state);
                    player.setInvulnerable(state.wasInvulnerable);
                    handler.disconnect(Component.literal("This server requires the MinePanel Fabric authentication mod."));
                }
            }), 3, TimeUnit.SECONDS);

            timer.schedule(() -> server.execute(() -> {
                if (pending.remove(uuid, state)) {
                    player.setInvulnerable(state.wasInvulnerable);
                    handler.disconnect(Component.literal("MinePanel login timed out."));
                }
            }), 90, TimeUnit.SECONDS);

            api.requestChallenge(uuid.toString()).whenComplete((nonce, error) -> server.execute(() -> {
                if (pending.get(uuid) != state) return;
                if (error != null) {
                    pending.remove(uuid, state);
                    player.setInvulnerable(state.wasInvulnerable);
                    handler.disconnect(Component.literal("Not whitelisted or authentication unavailable."));
                    return;
                }
                state.challenge = nonce;
                String prompt = Wire.buildPrompt(api.config(), uuid.toString(), nonce);
                timer.schedule(() -> server.execute(() -> {
                    if (pending.get(uuid) == state && ServerPlayNetworking.canSend(player, MinePanelAuth.PROMPT_ID)) {
                        FriendlyByteBuf buf = PacketByteBufs.create();
                        buf.writeUtf(prompt, 8192);
                        ServerPlayNetworking.send(player, MinePanelAuth.PROMPT_ID, buf);
                    }
                }), 500, TimeUnit.MILLISECONDS);
            }));
        });

        ServerPlayNetworking.registerGlobalReceiver(MinePanelAuth.TICKET_ID, (server, player, handler, buf, responseSender) -> {
            String raw = buf.readUtf(8192);
            UUID uuid = player.getUUID();
            Pending state = pending.get(uuid);
            if (state == null || state.challenge == null || !state.verifying.compareAndSet(false, true)) return;
            try {
                String ticket = Wire.extractTicket(raw);
                api.redeemTicket(uuid.toString(), state.challenge, ticket).whenComplete((res, error) -> server.execute(() -> {
                    if (!pending.remove(uuid, state)) return;
                    player.setInvulnerable(state.wasInvulnerable);
                    if (error != null) {
                        handler.disconnect(Component.literal("MinePanel authentication failed."));
                    } else {
                        player.sendSystemMessage(Component.literal("Authenticated. Welcome to the server."));
                    }
                }));
            } catch (Exception e) {
                pending.remove(uuid, state);
                player.setInvulnerable(state.wasInvulnerable);
                handler.disconnect(Component.literal("Invalid MinePanel authentication response."));
            }
        });

        ServerTickEvents.END_SERVER_TICK.register(server -> {
            for (ServerPlayer p : server.getPlayerList().getPlayers()) {
                Pending st = pending.get(p.getUUID());
                if (st != null && p.distanceToSqr(st.x, st.y, st.z) > 0.01) {
                    p.teleportTo(st.x, st.y, st.z);
                }
            }
        });

        ServerMessageEvents.ALLOW_CHAT_MESSAGE.register((msg, sender, params) -> !pending.containsKey(sender.getUUID()));
        ServerMessageEvents.ALLOW_COMMAND_MESSAGE.register((msg, source, params) ->
            source.getPlayer() == null || !pending.containsKey(source.getPlayer().getUUID()));
        UseBlockCallback.EVENT.register((player, world, hand, hit) ->
            pending.containsKey(player.getUUID()) ? InteractionResult.FAIL : InteractionResult.PASS);
        UseItemCallback.EVENT.register((player, world, hand) ->
            pending.containsKey(player.getUUID())
                ? InteractionResultHolder.fail(player.getItemInHand(hand))
                : InteractionResultHolder.pass(player.getItemInHand(hand)));
        AttackEntityCallback.EVENT.register((player, world, hand, entity, hit) ->
            pending.containsKey(player.getUUID()) ? InteractionResult.FAIL : InteractionResult.PASS);
        AttackBlockCallback.EVENT.register((player, world, hand, pos, dir) ->
            pending.containsKey(player.getUUID()) ? InteractionResult.FAIL : InteractionResult.PASS);
        PlayerBlockBreakEvents.BEFORE.register((world, player, pos, state, be) -> !pending.containsKey(player.getUUID()));

        ServerPlayConnectionEvents.DISCONNECT.register((handler, server) -> {
            Pending st = pending.remove(handler.player.getUUID());
            if (st != null) {
                handler.player.setInvulnerable(st.wasInvulnerable);
            }
        });

        ServerLifecycleEvents.SERVER_STOPPED.register(server -> {
            timer.shutdownNow();
            pending.clear();
        });
    }
}
