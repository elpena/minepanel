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
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.network.protocol.configuration.ServerConfigurationPacketListener;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.network.ConfigurationTask;
import net.minecraft.server.network.ServerConfigurationPacketListenerImpl;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.loading.FMLEnvironment;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.server.ServerStartingEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.network.configuration.ICustomConfigurationTask;
import net.neoforged.neoforge.network.event.RegisterConfigurationTasksEvent;
import net.neoforged.neoforge.network.event.RegisterPayloadHandlersEvent;
import net.neoforged.neoforge.network.handling.IPayloadContext;
import net.neoforged.neoforge.network.registration.PayloadRegistrar;

@Mod("minepanel_auth")
public final class MinePanelNeoForge {
    public record PromptPayload(String json) implements CustomPacketPayload {
        public static final Type<PromptPayload> TYPE = new Type<>(
            Objects.requireNonNull(ResourceLocation.tryBuild("minepanel", "neoforge_prompt"))
        );
        public static final StreamCodec<FriendlyByteBuf, PromptPayload> CODEC = StreamCodec.of(
            (buf, val) -> buf.writeUtf(val.json, 8192),
            buf -> new PromptPayload(buf.readUtf(8192))
        );
        @Override public Type<? extends CustomPacketPayload> type() { return TYPE; }
    }

    public record TicketPayload(String json) implements CustomPacketPayload {
        public static final Type<TicketPayload> TYPE = new Type<>(
            Objects.requireNonNull(ResourceLocation.tryBuild("minepanel", "neoforge_ticket"))
        );
        public static final StreamCodec<FriendlyByteBuf, TicketPayload> CODEC = StreamCodec.of(
            (buf, val) -> buf.writeUtf(val.json, 8192),
            buf -> new TicketPayload(buf.readUtf(8192))
        );
        @Override public Type<? extends CustomPacketPayload> type() { return TYPE; }
    }

    private static final ConfigurationTask.Type KEY = new ConfigurationTask.Type(
        Objects.requireNonNull(ResourceLocation.tryBuild("minepanel", "authenticate"))
    );
    private static final ConcurrentMap<ServerConfigurationPacketListener, Pending> PENDING = new ConcurrentHashMap<>();
    private static final ScheduledExecutorService TIMER = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "minepanel-nf-timeout");
        t.setDaemon(true);
        return t;
    });
    private static AuthApi api;

    private static final class Pending {
        final String uuid;
        volatile String nonce;
        final AtomicBoolean verifying = new AtomicBoolean();
        Pending(String uuid) { this.uuid = uuid; }
    }

    public MinePanelNeoForge(IEventBus modBus) {
        modBus.addListener(this::registerPayloads);
        if (FMLEnvironment.dist == Dist.DEDICATED_SERVER) {
            modBus.addListener(this::registerTasks);
            NeoForge.EVENT_BUS.addListener(this::starting);
            NeoForge.EVENT_BUS.addListener(this::stopped);
        }
    }

    private void starting(ServerStartingEvent event) {
        api = new AuthApi(AuthConfig.load());
    }

    private void stopped(ServerStoppedEvent event) {
        PENDING.clear();
        TIMER.shutdownNow();
    }

    private void registerPayloads(RegisterPayloadHandlersEvent event) {
        PayloadRegistrar registrar = event.registrar("1");
        registrar.configurationToClient(PromptPayload.TYPE, PromptPayload.CODEC, (payload, ctx) -> {
            if (FMLEnvironment.dist == Dist.CLIENT) {
                ctx.enqueueWork(() -> NeoForgeLoginScreen.open(
                    payload.json(),
                    ticketJson -> ctx.reply(new TicketPayload(ticketJson)),
                    () -> ctx.disconnect(Component.literal("MinePanel login cancelled."))
                ));
            }
        });
        registrar.configurationToServer(TicketPayload.TYPE, TicketPayload.CODEC, (payload, ctx) ->
            ctx.enqueueWork(() -> redeem(payload, ctx))
        );
    }

    private void registerTasks(RegisterConfigurationTasksEvent event) {
        ServerConfigurationPacketListener listener = event.getListener();
        if (!listener.hasChannel(PromptPayload.TYPE) || !(listener instanceof ServerConfigurationPacketListenerImpl impl)) {
            listener.disconnect(Component.literal("Install MinePanel for NeoForge."));
            return;
        }
        event.register(new ICustomConfigurationTask() {
            @Override
            public Type type() {
                return KEY;
            }

            @Override
            public void run(Consumer<CustomPacketPayload> sender) {
                Pending state = new Pending(impl.getOwner().getId().toString());
                PENDING.put(listener, state);
                TIMER.schedule(() -> {
                    if (PENDING.remove(listener, state)) {
                        listener.disconnect(Component.literal("MinePanel login timed out."));
                    }
                }, 90, TimeUnit.SECONDS);

                api.requestChallenge(state.uuid).whenComplete((nonce, error) -> {
                    if (PENDING.get(listener) != state) return;
                    if (error != null) {
                        PENDING.remove(listener);
                        listener.disconnect(Component.literal("Not whitelisted or authentication unavailable."));
                        return;
                    }
                    state.nonce = nonce;
                    String prompt = Wire.buildPrompt(api.config(), state.uuid, nonce);
                    sender.accept(new PromptPayload(prompt));
                });
            }
        });
    }

    private static void redeem(TicketPayload payload, IPayloadContext ctx) {
        if (!(ctx.listener() instanceof ServerConfigurationPacketListener listener)) return;
        Pending state = PENDING.get(listener);
        if (state == null || state.nonce == null || !state.verifying.compareAndSet(false, true)) return;
        try {
            String tok = Wire.extractTicket(payload.json());
            api.redeemTicket(state.uuid, state.nonce, tok).whenComplete((res, error) ->
                ctx.enqueueWork(() -> {
                    if (!PENDING.remove(listener, state)) return;
                    if (error != null) {
                        ctx.disconnect(Component.literal("MinePanel authentication failed."));
                    } else {
                        ctx.finishCurrentTask(KEY);
                    }
                })
            );
        } catch (Exception e) {
            PENDING.remove(listener);
            ctx.disconnect(Component.literal("Invalid MinePanel payload."));
        }
    }
}
