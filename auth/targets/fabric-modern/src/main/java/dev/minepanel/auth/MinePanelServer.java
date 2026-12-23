package dev.minepanel.auth;

import dev.minepanel.auth.common.AuthApi;
import dev.minepanel.auth.common.AuthConfig;
import dev.minepanel.auth.common.Wire;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.networking.v1.ServerConfigurationConnectionEvents;
import net.fabricmc.fabric.api.networking.v1.ServerConfigurationNetworking;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.Packet;
import net.minecraft.server.network.ConfigurationTask;
import net.minecraft.server.network.ServerConfigurationPacketListenerImpl;

public final class MinePanelServer {
    private static final ConfigurationTask.Type KEY = new ConfigurationTask.Type("minepanel:authenticate");
    private final ConcurrentMap<ServerConfigurationPacketListenerImpl, Pending> pending = new ConcurrentHashMap<>();
    private final ScheduledExecutorService timer = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "minepanel-timeouts");
        t.setDaemon(true);
        return t;
    });
    private AuthApi api;

    private static final class Pending {
        final String uuid;
        volatile String challenge;
        final AtomicBoolean verifying = new AtomicBoolean();

        Pending(String uuid) {
            this.uuid = uuid;
        }
    }

    public void initialize() {
        this.api = new AuthApi(AuthConfig.load());
        ServerConfigurationConnectionEvents.CONFIGURE.register((handler, server) -> {
            if ("MinePanelCCTV".equals(handler.getOwner().getName())) { return; }
            if (!ServerConfigurationNetworking.canSend(handler, PromptPayload.ID)) {
                handler.disconnect(Component.literal("This server requires the MinePanel Fabric authentication mod."));
                return;
            }
            Pending state = new Pending(handler.getOwner().getId().toString());
            pending.put(handler, state);
            timer.schedule(() -> server.execute(() -> {
                if (pending.remove(handler, state)) {
                    handler.disconnect(Component.literal("MinePanel login timed out."));
                }
            }), 90, TimeUnit.SECONDS);

            handler.addTask(new ConfigurationTask() {
                @Override
                public Type type() {
                    return KEY;
                }

                @Override
                public void start(Consumer<Packet<?>> sender) {
                    api.requestChallenge(state.uuid).whenComplete((nonce, error) -> server.execute(() -> {
                        if (pending.get(handler) != state) return;
                        if (error != null) {
                            pending.remove(handler);
                            handler.disconnect(Component.literal("Not whitelisted or authentication unavailable."));
                            return;
                        }
                        state.challenge = nonce;
                        String prompt = Wire.buildPrompt(api.config(), state.uuid, nonce);
                        sender.accept(ServerConfigurationNetworking.createS2CPacket(new PromptPayload(prompt)));
                    }));
                }
            });
        });

        ServerConfigurationNetworking.registerGlobalReceiver(TicketPayload.ID, (payload, context) -> {
            var handler = context.networkHandler();
            var state = pending.get(handler);
            if (state == null || state.challenge == null || !state.verifying.compareAndSet(false, true)) return;
            try {
                String ticket = Wire.extractTicket(payload.json());
                api.redeemTicket(state.uuid, state.challenge, ticket).whenComplete((res, error) -> context.server().execute(() -> {
                    if (!pending.remove(handler, state)) return;
                    if (error != null) {
                        handler.disconnect(Component.literal("MinePanel authentication failed."));
                    } else {
                        handler.completeTask(KEY);
                    }
                }));
            } catch (Exception e) {
                pending.remove(handler);
                handler.disconnect(Component.literal("Invalid MinePanel authentication response."));
            }
        });

        ServerConfigurationConnectionEvents.DISCONNECT.register((handler, server) -> pending.remove(handler));
        ServerLifecycleEvents.SERVER_STOPPED.register(server -> {
            timer.shutdownNow();
            pending.clear();
        });
    }
}
