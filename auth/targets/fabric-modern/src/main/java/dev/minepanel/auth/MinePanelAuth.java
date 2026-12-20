package dev.minepanel.auth;

import net.fabricmc.api.EnvType;
import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.networking.v1.PayloadTypeRegistry;
import net.fabricmc.loader.api.FabricLoader;

public final class MinePanelAuth implements ModInitializer {
    @Override
    public void onInitialize() {
        PayloadTypeRegistry.configurationS2C().register(PromptPayload.ID, PromptPayload.CODEC);
        PayloadTypeRegistry.configurationC2S().register(TicketPayload.ID, TicketPayload.CODEC);
        PayloadTypeRegistry.playS2C().register(PromptPayload.ID, PromptPayload.CODEC);
        PayloadTypeRegistry.playC2S().register(TicketPayload.ID, TicketPayload.CODEC);
        if (FabricLoader.getInstance().getEnvironmentType() == EnvType.SERVER) {
            new MinePanelServer().initialize();
        }
    }
}
