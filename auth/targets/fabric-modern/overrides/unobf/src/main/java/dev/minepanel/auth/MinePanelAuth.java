package dev.minepanel.auth;

import net.fabricmc.api.EnvType;
import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.networking.v1.PayloadTypeRegistry;
import net.fabricmc.loader.api.FabricLoader;

public final class MinePanelAuth implements ModInitializer {
    @Override
    public void onInitialize() {
        PayloadTypeRegistry.clientboundConfiguration().register(PromptPayload.ID, PromptPayload.CODEC);
        PayloadTypeRegistry.serverboundConfiguration().register(TicketPayload.ID, TicketPayload.CODEC);
        PayloadTypeRegistry.clientboundPlay().register(PromptPayload.ID, PromptPayload.CODEC);
        PayloadTypeRegistry.serverboundPlay().register(TicketPayload.ID, TicketPayload.CODEC);
        if (FabricLoader.getInstance().getEnvironmentType() == EnvType.SERVER) {
            new MinePanelServer().initialize();
        }
    }
}
