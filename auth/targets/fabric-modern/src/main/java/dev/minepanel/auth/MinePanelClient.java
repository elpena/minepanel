package dev.minepanel.auth;

import com.google.gson.JsonParser;
import java.util.Objects;
import java.util.concurrent.CompletableFuture;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.networking.v1.ClientConfigurationNetworking;
import net.fabricmc.fabric.api.client.networking.v1.ClientLoginNetworking;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayNetworking;
import net.fabricmc.fabric.api.networking.v1.PacketByteBufs;
import net.fabricmc.fabric.api.networking.v1.PacketSender;
import net.minecraft.client.Minecraft;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceLocation;

public final class MinePanelClient implements ClientModInitializer {
    private static final ResourceLocation LOGIN_ID = Objects.requireNonNull(ResourceLocation.tryBuild("minepanel", "login"));

    private void prompt(PromptPayload payload, PacketSender sender) {
        Minecraft.getInstance().execute(() -> {
            try {
                Minecraft.getInstance().setScreen(new LoginScreen(
                    JsonParser.parseString(payload.json()).getAsJsonObject(),
                    ticket -> sender.sendPacket(new TicketPayload(ticket)),
                    () -> sender.disconnect(Component.literal("MinePanel login cancelled."))
                ));
            } catch (Exception e) {
                sender.disconnect(Component.literal("Server supplied an invalid MinePanel HTTPS endpoint."));
            }
        });
    }

    @Override
    public void onInitializeClient() {
        ClientLoginNetworking.registerGlobalReceiver(LOGIN_ID, (client, handler, buffer, callbacks) -> {
            CompletableFuture<FriendlyByteBuf> answer = new CompletableFuture<>();
            String json = buffer.readUtf(8192);
            client.execute(() -> {
                try {
                    client.setScreen(new LoginScreen(
                        JsonParser.parseString(json).getAsJsonObject(),
                        ticket -> {
                            FriendlyByteBuf response = PacketByteBufs.create();
                            response.writeUtf(ticket, 8192);
                            answer.complete(response);
                        },
                        () -> answer.complete(null)
                    ));
                } catch (Exception error) {
                    answer.complete(null);
                }
            });
            return answer;
        });
        ClientConfigurationNetworking.registerGlobalReceiver(PromptPayload.ID, (payload, context) -> prompt(payload, context.responseSender()));
        ClientPlayNetworking.registerGlobalReceiver(PromptPayload.ID, (payload, context) -> prompt(payload, context.responseSender()));
    }
}
