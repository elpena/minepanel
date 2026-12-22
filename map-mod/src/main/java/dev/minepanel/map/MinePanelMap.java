package dev.minepanel.map;

import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.material.MapColor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;

/**
 * Server-side terrain scanner for MinePanel.
 * Renders a shaded top-down PNG around the active player (or world spawn)
 * into <server>/minepanel-map/overworld.png + meta.json every ~5 seconds.
 * Players do NOT need to install this mod.
 */
public final class MinePanelMap implements DedicatedServerModInitializer {
    private static final Logger LOG = LoggerFactory.getLogger("minepanel-map");
    private static final int RADIUS = 256;          // 512 x 512 blocks
    private static final int STEP = 2;              // 1 pixel = 2x2 blocks
    private static final int SIZE = (RADIUS * 2) / STEP; // 256 x 256 PNG
    private static final int INTERVAL_TICKS = 200;  // ~10 seconds
    private int ticks = 0;

    @Override
    public void onInitializeServer() {
        LOG.info("MinePanel Terrain Map scanner initialized (server-side only)");
        ServerTickEvents.END_SERVER_TICK.register(this::onTick);
    }

    private void onTick(MinecraftServer server) {
        if (++ticks < INTERVAL_TICKS) return;
        ticks = 0;
        ServerLevel level = server.overworld();
        if (level == null) return;

        int cx = level.getSharedSpawnPos().getX();
        int cz = level.getSharedSpawnPos().getZ();
        if (!server.getPlayerList().getPlayers().isEmpty()) {
            ServerPlayer p = server.getPlayerList().getPlayers().get(0);
            if (p.level() == level) {
                cx = p.getBlockX();
                cz = p.getBlockZ();
            }
        }

        int minX = cx - RADIUS;
        int minZ = cz - RADIUS;
        BufferedImage img = new BufferedImage(SIZE, SIZE, BufferedImage.TYPE_INT_ARGB);
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();

        for (int px = 0; px < SIZE; px++) {
            int wx = minX + px * STEP;
            int prevY = Integer.MIN_VALUE;
            for (int pz = 0; pz < SIZE; pz++) {
                int wz = minZ + pz * STEP;
                int y = level.getHeight(Heightmap.Types.WORLD_SURFACE, wx, wz) - 1;
                pos.set(wx, Math.max(level.getMinBuildHeight(), y), wz);
                BlockState state = level.getBlockState(pos);
                MapColor mc = state.getMapColor(level, pos);
                int rgb = (mc == null || mc == MapColor.NONE) ? 0x162032 : mc.col;

                // Subtle topographic height shading
                double shade = 1.0;
                if (prevY != Integer.MIN_VALUE) {
                    if (y > prevY) shade = 1.18;
                    else if (y < prevY) shade = 0.80;
                }
                prevY = y;

                int r = clamp((int) (((rgb >> 16) & 255) * shade));
                int g = clamp((int) (((rgb >> 8) & 255) * shade));
                int b = clamp((int) ((rgb & 255) * shade));
                img.setRGB(px, pz, (0xFF << 24) | (r << 16) | (g << 8) | b);
            }
        }

        Path outDir = server.getServerDirectory().resolve("minepanel-map");
        try {
            Files.createDirectories(outDir);
            Path tmpPng = outDir.resolve("overworld.tmp.png");
            Path dstPng = outDir.resolve("overworld.png");
            ImageIO.write(img, "PNG", tmpPng.toFile());
            Files.move(tmpPng, dstPng, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);

            String meta = String.format(
                    "{\"minX\":%d,\"minZ\":%d,\"maxX\":%d,\"maxZ\":%d,\"size\":%d,\"updatedAt\":%d}",
                    minX, minZ, minX + RADIUS * 2, minZ + RADIUS * 2, SIZE, System.currentTimeMillis() / 1000L
            );
            Path tmpMeta = outDir.resolve("meta.tmp.json");
            Path dstMeta = outDir.resolve("meta.json");
            Files.writeString(tmpMeta, meta, StandardCharsets.UTF_8);
            Files.move(tmpMeta, dstMeta, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (IOException err) {
            LOG.warn("Failed to write terrain map snapshot: {}", err.getMessage());
        }
    }

    private static int clamp(int v) {
        return Math.max(0, Math.min(255, v));
    }
}
