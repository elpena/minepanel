package dev.minepanel.auth;

import dev.minepanel.auth.common.AuthApi;
import dev.minepanel.auth.common.AuthConfig;
import dev.minepanel.auth.common.Wire;
import java.util.Objects;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import net.minecraft.network.Connection;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.Packet;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.network.ConfigurationTask;
import net.minecraft.server.network.ServerConfigurationPacketListenerImpl;
import net.minecraftforge.api.distmarker.Dist;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.event.network.GatherLoginConfigurationTasksEvent;
import net.minecraftforge.event.server.ServerStartingEvent;
import net.minecraftforge.event.server.ServerStoppedEvent;
import net.minecraftforge.eventbus.api.EventPriority;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.loading.FMLEnvironment;
import net.minecraftforge.network.ChannelBuilder;
import net.minecraftforge.network.NetworkDirection;
import net.minecraftforge.network.SimpleChannel;
import net.minecraftforge.server.ServerLifecycleHooks;

@Mod("minepanel_auth")
public final class MinePanelForge {
    static final SimpleChannel CHANNEL = ChannelBuilder
        .named(Objects.requireNonNull(ResourceLocation.tryBuild("minepanel", "forge")))
        .networkProtocolVersion(1)
        .simpleChannel();
    private static final ConfigurationTask.Type KEY = new ConfigurationTask.Type("minepanel:authenticate");
    private static final ConcurrentMap<Connection, Pending> PENDING = new ConcurrentHashMap<>();
    private static AuthApi api;
    private static final ScheduledExecutorService TIMER = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "minepanel-timeout");
        t.setDaemon(true);
        return t;
    });

    record Prompt(String json) {}
    record Ticket(String json) {}

    private static final class Pending {
        final String uuid;
        volatile String nonce;
        final AtomicBoolean verifying = new AtomicBoolean();

        Pending(String uuid) {
            this.uuid = uuid;
        }
    }

    public MinePanelForge() {
        CHANNEL.messageBuilder(Prompt.class, NetworkDirection.CONFIGURATION_TO_CLIENT)
            .encoder((m, b) -> b.writeUtf(m.json, 8192))
            .decoder(b -> new Prompt(b.readUtf(8192)))
            .consumerMainThread((m, c) -> {
                if (FMLEnvironment.dist == Dist.CLIENT) {
                    ForgeLoginScreen.open(m.json, c.getConnection());
                }
            }).add();
        CHANNEL.messageBuilder(Ticket.class, NetworkDirection.CONFIGURATION_TO_SERVER)
            .encoder((m, b) -> b.writeUtf(m.json, 8192))
            .decoder(b -> new Ticket(b.readUtf(8192)))
            .consumerMainThread((m, c) -> redeem(m, c.getConnection())).add();
        CHANNEL.build();

        if (FMLEnvironment.dist == Dist.DEDICATED_SERVER) {
            MinecraftForge.EVENT_BUS.addListener(this::starting);
            MinecraftForge.EVENT_BUS.addListener(EventPriority.LOWEST, this::configure);
            MinecraftForge.EVENT_BUS.addListener(this::stopped);
        }
    }

    private void starting(ServerStartingEvent event) {
        api = new AuthApi(AuthConfig.load());
    }

    private void configure(GatherLoginConfigurationTasksEvent event) {
        Connection connection = event.getConnection();
        if (!(connection.getPacketListener() instanceof ServerConfigurationPacketListenerImpl handler)) {
            connection.disconnect(Component.literal("Install MinePanel for Forge."));
            return;
        }
        event.addTask(new ConfigurationTask() {
            @Override
            public Type type() {
                return KEY;
            }

            @Override
            public void start(Consumer<Packet<?>> sender) {
                if (!CHANNEL.isRemotePresent(connection)) {
                    connection.disconnect(Component.literal("Install MinePanel for Forge."));
                    return;
                }
                Pending state = new Pending(handler.getOwner().getId().toString());
                PENDING.put(connection, state);
                TIMER.schedule(() -> {
                    if (PENDING.remove(connection, state)) {
                        connection.disconnect(Component.literal("MinePanel login timed out."));
                    }
                }, 90, TimeUnit.SECONDS);

                api.requestChallenge(state.uuid).whenComplete((nonce, error) -> {
                    if (PENDING.get(connection) != state) return;
                    if (error != null) {
                        PENDING.remove(connection);
                        connection.disconnect(Component.literal("Not whitelisted or authentication unavailable."));
                        return;
                    }
                    state.nonce = nonce;
                    String prompt = Wire.buildPrompt(api.config(), state.uuid, nonce);
                    CHANNEL.send(new Prompt(prompt), connection);
                });
            }
        });
    }

    private static void redeem(Ticket ticket, Connection connection) {
        Pending state = PENDING.get(connection);
        if (state == null || state.nonce == null || !state.verifying.compareAndSet(false, true)) return;
        try {
            String tok = Wire.extractTicket(ticket.json);
            api.redeemTicket(state.uuid, state.nonce, tok).whenComplete((result, error) -> {
                if (!PENDING.remove(connection, state)) return;
                if (error != null) {
                    connection.disconnect(Component.literal("MinePanel authentication failed."));
                } else if (connection.getPacketListener() instanceof ServerConfigurationPacketListenerImpl handler) {
                    ServerLifecycleHooks.getCurrentServer().execute(() -> handler.finishCurrentTask(KEY));
                }
            });
        } catch (Exception e) {
            PENDING.remove(connection);
            connection.disconnect(Component.literal("Invalid MinePanel payload."));
        }
    }

    private void stopped(ServerStoppedEvent event) {
        PENDING.clear();
        TIMER.shutdownNow();
    }
}
