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
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.level.ServerPlayer;
import net.minecraftforge.api.distmarker.Dist;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.event.CommandEvent;
import net.minecraftforge.event.ServerChatEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.event.entity.item.ItemTossEvent;
import net.minecraftforge.event.entity.living.LivingAttackEvent;
import net.minecraftforge.event.entity.player.EntityItemPickupEvent;
import net.minecraftforge.event.entity.player.PlayerEvent;
import net.minecraftforge.event.entity.player.PlayerInteractEvent;
import net.minecraftforge.event.level.BlockEvent;
import net.minecraftforge.event.server.ServerStartingEvent;
import net.minecraftforge.event.server.ServerStoppedEvent;
import net.minecraftforge.fml.DistExecutor;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.loading.FMLEnvironment;
import net.minecraftforge.network.NetworkEvent;
import net.minecraftforge.network.NetworkRegistry;
import net.minecraftforge.network.PacketDistributor;
import net.minecraftforge.network.simple.SimpleChannel;

@Mod("minepanel_auth")
public final class MinePanelForgeLegacy {
    private static final String PROTOCOL = "1";
    static final SimpleChannel CHANNEL = NetworkRegistry.newSimpleChannel(
        new ResourceLocation("minepanel", "forge"),
        () -> PROTOCOL,
        PROTOCOL::equals,
        PROTOCOL::equals
    );
    private static final ConcurrentMap<UUID, Pending> PENDING = new ConcurrentHashMap<>();
    private static final ScheduledExecutorService TIMER = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "minepanel-timeout");
        t.setDaemon(true);
        return t;
    });
    private static AuthApi api;

    record Prompt(String json) {}
    record Ticket(String json) {}

    private static final class Pending {
        final double x, y, z;
        final boolean wasInvulnerable;
        volatile String nonce;
        final AtomicBoolean verifying = new AtomicBoolean();

        Pending(double x, double y, double z, boolean wasInvulnerable) {
            this.x = x;
            this.y = y;
            this.z = z;
            this.wasInvulnerable = wasInvulnerable;
        }
    }

    public MinePanelForgeLegacy() {
        CHANNEL.registerMessage(
            0,
            Prompt.class,
            (m, b) -> b.writeUtf(m.json, 8192),
            b -> new Prompt(b.readUtf(8192)),
            (m, ctxSup) -> {
                NetworkEvent.Context ctx = ctxSup.get();
                ctx.enqueueWork(() -> DistExecutor.unsafeRunWhenOn(Dist.CLIENT, () -> () -> ForgeLegacyLoginScreen.open(m.json)));
                ctx.setPacketHandled(true);
            }
        );
        CHANNEL.registerMessage(
            1,
            Ticket.class,
            (m, b) -> b.writeUtf(m.json, 8192),
            b -> new Ticket(b.readUtf(8192)),
            (m, ctxSup) -> {
                NetworkEvent.Context ctx = ctxSup.get();
                ctx.enqueueWork(() -> {
                    ServerPlayer sender = ctx.getSender();
                    if (sender != null) redeem(m, sender);
                });
                ctx.setPacketHandled(true);
            }
        );

        if (FMLEnvironment.dist == Dist.DEDICATED_SERVER) {
            MinecraftForge.EVENT_BUS.addListener(this::starting);
            MinecraftForge.EVENT_BUS.addListener(this::stopped);
            MinecraftForge.EVENT_BUS.addListener(this::loggedIn);
            MinecraftForge.EVENT_BUS.addListener(this::loggedOut);
            MinecraftForge.EVENT_BUS.addListener(this::playerTick);
            MinecraftForge.EVENT_BUS.addListener(this::onChat);
            MinecraftForge.EVENT_BUS.addListener(this::onCommand);
            MinecraftForge.EVENT_BUS.addListener(this::onInteract);
            MinecraftForge.EVENT_BUS.addListener(this::onAttack);
            MinecraftForge.EVENT_BUS.addListener(this::onToss);
            MinecraftForge.EVENT_BUS.addListener(this::onPickup);
            MinecraftForge.EVENT_BUS.addListener(this::onBreak);
            MinecraftForge.EVENT_BUS.addListener(this::onPlace);
        }
    }

    private void starting(ServerStartingEvent event) {
        api = new AuthApi(AuthConfig.load());
    }

    private void stopped(ServerStoppedEvent event) {
        PENDING.clear();
        TIMER.shutdownNow();
    }

    private void loggedIn(PlayerEvent.PlayerLoggedInEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        UUID uuid = player.getUUID();
        Pending state = new Pending(player.getX(), player.getY(), player.getZ(), player.isInvulnerable());
        PENDING.put(uuid, state);
        player.setInvulnerable(true);

        var server = player.getServer();
        TIMER.schedule(() -> {
            if (server != null) {
                server.execute(() -> {
                    if (PENDING.remove(uuid, state)) {
                        player.setInvulnerable(state.wasInvulnerable);
                        player.connection.disconnect(Component.literal("MinePanel login timed out."));
                    }
                });
            }
        }, 90, TimeUnit.SECONDS);

        api.requestChallenge(uuid.toString()).whenComplete((nonce, error) -> {
            if (server == null) return;
            server.execute(() -> {
                if (PENDING.get(uuid) != state) return;
                if (error != null) {
                    PENDING.remove(uuid, state);
                    player.setInvulnerable(state.wasInvulnerable);
                    player.connection.disconnect(Component.literal("Not whitelisted or authentication unavailable."));
                    return;
                }
                state.nonce = nonce;
                String prompt = Wire.buildPrompt(api.config(), uuid.toString(), nonce);
                TIMER.schedule(() -> server.execute(() -> {
                    if (PENDING.get(uuid) == state) {
                        CHANNEL.send(PacketDistributor.PLAYER.with(() -> player), new Prompt(prompt));
                    }
                }), 500, TimeUnit.MILLISECONDS);
            });
        });
    }

    private static void redeem(Ticket ticket, ServerPlayer player) {
        UUID uuid = player.getUUID();
        Pending state = PENDING.get(uuid);
        if (state == null || state.nonce == null || !state.verifying.compareAndSet(false, true)) return;
        var server = player.getServer();
        try {
            String tok = Wire.extractTicket(ticket.json);
            api.redeemTicket(uuid.toString(), state.nonce, tok).whenComplete((res, error) -> {
                if (server == null) return;
                server.execute(() -> {
                    if (!PENDING.remove(uuid, state)) return;
                    player.setInvulnerable(state.wasInvulnerable);
                    if (error != null) {
                        player.connection.disconnect(Component.literal("MinePanel authentication failed."));
                    } else {
                        player.sendSystemMessage(Component.literal("Authenticated. Welcome to the server."));
                    }
                });
            });
        } catch (Exception e) {
            PENDING.remove(uuid, state);
            player.setInvulnerable(state.wasInvulnerable);
            player.connection.disconnect(Component.literal("Invalid MinePanel payload."));
        }
    }

    private void loggedOut(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() instanceof ServerPlayer sp) {
            Pending st = PENDING.remove(sp.getUUID());
            if (st != null) sp.setInvulnerable(st.wasInvulnerable);
        }
    }

    private void playerTick(TickEvent.PlayerTickEvent event) {
        if (event.phase == TickEvent.Phase.END && event.player instanceof ServerPlayer sp) {
            Pending st = PENDING.get(sp.getUUID());
            if (st != null && sp.distanceToSqr(st.x, st.y, st.z) > 0.01) {
                sp.teleportTo(st.x, st.y, st.z);
            }
        }
    }

    private boolean isBlocked(Object entity) {
        return entity instanceof ServerPlayer sp && PENDING.containsKey(sp.getUUID());
    }

    private void onChat(ServerChatEvent e) { if (isBlocked(e.getPlayer())) e.setCanceled(true); }
    private void onCommand(CommandEvent e) { if (isBlocked(e.getParseResults().getContext().getSource().getEntity())) e.setCanceled(true); }
    private void onInteract(PlayerInteractEvent e) { if (e.isCancelable() && isBlocked(e.getEntity())) e.setCanceled(true); }
    private void onAttack(LivingAttackEvent e) { if (isBlocked(e.getEntity()) || isBlocked(e.getSource().getEntity())) e.setCanceled(true); }
    private void onToss(ItemTossEvent e) { if (isBlocked(e.getPlayer())) e.setCanceled(true); }
    private void onPickup(EntityItemPickupEvent e) { if (isBlocked(e.getEntity())) e.setCanceled(true); }
    private void onBreak(BlockEvent.BreakEvent e) { if (isBlocked(e.getPlayer())) e.setCanceled(true); }
    private void onPlace(BlockEvent.EntityPlaceEvent e) { if (isBlocked(e.getEntity())) e.setCanceled(true); }
}
