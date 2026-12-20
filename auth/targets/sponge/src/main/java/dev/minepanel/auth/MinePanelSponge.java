package dev.minepanel.auth;

import dev.minepanel.auth.common.AuthApi;
import dev.minepanel.auth.common.AuthConfig;
import dev.minepanel.auth.common.Wire;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import net.kyori.adventure.text.Component;
import org.spongepowered.api.ResourceKey;
import org.spongepowered.api.Sponge;
import org.spongepowered.api.event.Listener;
import org.spongepowered.api.event.lifecycle.ConstructPluginEvent;
import org.spongepowered.api.event.network.ServerSideConnectionEvent;
import org.spongepowered.api.network.ServerSideConnection;
import org.spongepowered.api.network.channel.raw.RawDataChannel;
import org.spongepowered.plugin.builtin.jvm.Plugin;

@Plugin("minepanel_auth")
public final class MinePanelSponge {
    private AuthApi api;
    private RawDataChannel channel;
    private final Set<ServerSideConnection> verified = ConcurrentHashMap.newKeySet();

    @Listener
    public void construct(ConstructPluginEvent event) {
        api = new AuthApi(AuthConfig.load());
        channel = Sponge.channelManager().ofType(ResourceKey.of("minepanel", "login"), RawDataChannel.class);
    }

    @Listener
    public void handshake(ServerSideConnectionEvent.Handshake event) {
        var connection = event.connection();
        if (api == null || channel == null) {
            connection.close(Component.text("Authentication unavailable."));
            return;
        }
        String uuid = event.profile().uniqueId().toString();
        try {
            String nonce = api.requestChallenge(uuid).join();
            String prompt = Wire.buildPrompt(api.config(), uuid, nonce);
            channel.handshake().sendTo(connection, buf -> buf.writeString(prompt))
                .orTimeout(90, TimeUnit.SECONDS)
                .whenComplete((buffer, error) -> {
                    try {
                        if (error != null) throw new IllegalStateException("Missing mod or timeout");
                        String ticket = Wire.extractTicket(buffer.readString());
                        api.redeemTicket(uuid, nonce, ticket).join();
                        verified.add(connection);
                    } catch (Exception failure) {
                        connection.close(Component.text("Install the MinePanel Fabric client mod and authenticate. Login failed."));
                    }
                });
        } catch (Exception error) {
            connection.close(Component.text("Not whitelisted or authentication unavailable."));
        }
    }

    @Listener
    public void login(ServerSideConnectionEvent.Login event) {
        if (!verified.remove(event.connection())) {
            event.setCancelled(true);
            event.connection().close(Component.text("MinePanel authentication is required."));
        }
    }

    @Listener
    public void disconnect(ServerSideConnectionEvent.Disconnect event) {
        verified.remove(event.connection());
    }
}
