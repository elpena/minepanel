package dev.minepanel.auth;

import com.google.gson.JsonParser;
import java.util.concurrent.CompletableFuture;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.networking.v1.ClientLoginNetworking;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayNetworking;
import net.fabricmc.fabric.api.networking.v1.PacketByteBufs;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.chat.Component;

public final class MinePanelClient implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        ClientLoginNetworking.registerGlobalReceiver(MinePanelAuth.LOGIN_ID, (client, handler, buffer, callbacks) -> {
            CompletableFuture<FriendlyByteBuf> answer = new CompletableFuture<>();
            String json = buffer.readUtf(8192);
            client.execute(() -> {
                try {
                    client.setScreen(new LoginScreen(
                        JsonParser.parseString(json).getAsJsonObject(),
                        ticketPayload -> {
                            FriendlyByteBuf resp = PacketByteBufs.create();
                            resp.writeUtf(ticketPayload, 8192);
                            answer.complete(resp);
                        },
                        () -> answer.complete(null)
                    ));
                } catch (Exception err) {
                    answer.complete(null);
                }
            });
            return answer;
        });

        ClientPlayNetworking.registerGlobalReceiver(MinePanelAuth.PROMPT_ID, (client, handler, buf, responseSender) -> {
            String json = buf.readUtf(8192);
            client.execute(() -> {
                try {
                    client.setScreen(new LoginScreen(
                        JsonParser.parseString(json).getAsJsonObject(),
                        ticketPayload -> {
                            FriendlyByteBuf out = PacketByteBufs.create();
                            out.writeUtf(ticketPayload, 8192);
                            ClientPlayNetworking.send(MinePanelAuth.TICKET_ID, out);
                        },
                        () -> handler.getConnection().disconnect(Component.literal("MinePanel login cancelled."))
                    ));
                } catch (Exception e) {
                    handler.getConnection().disconnect(Component.literal("Server supplied an invalid MinePanel HTTPS endpoint."));
                }
            });
        });
    }
}
