package dev.minepanel.map;

import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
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
 * Lightweight, zero-lag server-side terrain scanner & 20-TPS CCTV camera follower for MinePanel.
 */
public final class MinePanelMap implements DedicatedServerModInitializer {
    private static final Logger LOG = LoggerFactory.getLogger("minepanel-map");
    private static final int RADIUS = 128;               // 256 x 256 blocks
    private static final int STEP = 2;                   // 1 pixel = 2x2 blocks
    private static final int SIZE = (RADIUS * 2) / STEP; // 128 x 128 PNG
    private static final int INTERVAL_TICKS = 100;       // ~5 seconds
    private int ticks = 0;
    private int cctvPollTicks = 0;
    private String cctvTarget = null;
    private boolean cctvFirstPerson = true;

    @Override
    public void onInitializeServer() {
        LOG.info("MinePanel Terrain Map + 20-TPS CCTV Follow initialized");
        ServerTickEvents.END_SERVER_TICK.register(this::onTick);
    }

    private void updateCctvFollow(MinecraftServer server) {
        if (++cctvPollTicks >= 10) {
            cctvPollTicks = 0;
            Path cfg = server.getServerDirectory().resolve("minepanel-map").resolve("cctv.txt");
            if (Files.isRegularFile(cfg)) {
                try {
                    String raw = Files.readString(cfg, StandardCharsets.UTF_8).trim();
                    if (!raw.isEmpty()) {
                        String[] parts = raw.split("\\|", 2);
                        cctvTarget = parts[0].trim();
                        cctvFirstPerson = parts.length < 2 || !"third".equalsIgnoreCase(parts[1].trim());
                    } else {
                        cctvTarget = null;
                    }
                } catch (IOException ignored) {
                    cctvTarget = null;
                }
            } else {
                cctvTarget = null;
            }
        }
        if (cctvTarget == null || cctvTarget.isEmpty()) return;
        ServerPlayer bot = server.getPlayerList().getPlayerByName("MinePanelCCTV");
        ServerPlayer target = server.getPlayerList().getPlayerByName(cctvTarget);
        if (bot == null || target == null || bot == target) return;
        if (bot.gameMode.getGameModeForPlayer() != GameType.SPECTATOR) {
            bot.setGameMode(GameType.SPECTATOR);
        }
        float yaw = target.getYRot();
        float pitch = target.getXRot();
        double yawRad = Math.toRadians(yaw);
        double lookX = -Math.sin(yawRad);
        double lookZ = Math.cos(yawRad);
        double dist = cctvFirstPerson ? 0.55 : -3.5;
        double dy = cctvFirstPerson ? 0.0 : 0.85;
        double tx = target.getX() + lookX * dist;
        double ty = target.getY() + dy;
        double tz = target.getZ() + lookZ * dist;
        bot.teleportTo(target.serverLevel(), tx, ty, tz, yaw, pitch);
    }

    private void onTick(MinecraftServer server) {
        updateCctvFollow(server);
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
        int[][] heights = new int[SIZE][SIZE];
        int[][] colors = new int[SIZE][SIZE];
        boolean[][] loaded = new boolean[SIZE][SIZE];
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();

        for (int px = 0; px < SIZE; px++) {
            int wx = minX + px * STEP;
            for (int pz = 0; pz < SIZE; pz++) {
                int wz = minZ + pz * STEP;
                LevelChunk chunk = level.getChunkSource().getChunkNow(wx >> 4, wz >> 4);
                if (chunk == null) continue;
                int y = chunk.getHeight(Heightmap.Types.WORLD_SURFACE, wx & 15, wz & 15);
                pos.set(wx, Math.max(level.getMinBuildHeight(), y), wz);
                BlockState state = chunk.getBlockState(pos);
                MapColor mc = state.getMapColor(level, pos);
                heights[px][pz] = y;
                colors[px][pz] = (mc == null || mc == MapColor.NONE) ? 0x162032 : mc.col;
                loaded[px][pz] = true;
            }
        }

        BufferedImage img = new BufferedImage(SIZE, SIZE, BufferedImage.TYPE_INT_ARGB);
        for (int px = 0; px < SIZE; px++) {
            for (int pz = 0; pz < SIZE; pz++) {
                if (!loaded[px][pz]) {
                    img.setRGB(px, pz, 0x00000000);
                    continue;
                }
                int y = heights[px][pz];
                int rgb = colors[px][pz];
                double shade = 1.0;
                if (pz > 0 && loaded[px][pz - 1]) {
                    int dy = y - heights[px][pz - 1];
                    shade += Math.max(-0.22, Math.min(0.22, dy * 0.045));
                }
                if (px > 0 && loaded[px - 1][pz]) {
                    int dx = y - heights[px - 1][pz];
                    shade += Math.max(-0.14, Math.min(0.14, dx * 0.03));
                }
                shade += Math.max(-0.12, Math.min(0.16, (y - 68) * 0.003));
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
