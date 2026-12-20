package dev.minepanel.auth;

import net.fabricmc.api.EnvType;
import net.fabricmc.api.ModInitializer;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.resources.ResourceLocation;

public final class MinePanelAuth implements ModInitializer {
    public static final ResourceLocation PROMPT_ID = new ResourceLocation("minepanel", "prompt");
    public static final ResourceLocation TICKET_ID = new ResourceLocation("minepanel", "ticket");
    public static final ResourceLocation LOGIN_ID = new ResourceLocation("minepanel", "login");

    @Override
    public void onInitialize() {
        if (FabricLoader.getInstance().getEnvironmentType() == EnvType.SERVER) {
            new MinePanelServer().initialize();
        }
    }
}
