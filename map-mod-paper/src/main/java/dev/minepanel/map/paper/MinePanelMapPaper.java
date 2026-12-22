package dev.minepanel.map.paper;

import org.bukkit.Bukkit;
import org.bukkit.Location;
import org.bukkit.Material;
import org.bukkit.World;
import org.bukkit.block.Block;
import org.bukkit.entity.Player;
import org.bukkit.plugin.java.JavaPlugin;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;

/**
 * Paper server-side terrain scanner for MinePanel (MC 1.20.1+).
 * Writes a shaded 256x256 PNG covering 512x512 blocks to <server>/minepanel-map/overworld.png.
 */
public final class MinePanelMapPaper extends JavaPlugin {
    private static final int RADIUS = 256;
    private static final int STEP = 2;
    private static final int SIZE = (RADIUS * 2) / STEP;

    @Override
    public void onEnable() {
        getLogger().info("MinePanel Terrain Map (Paper) enabled — server-side only.");
        Bukkit.getScheduler().runTaskTimer(this, this::scan, 100L, 200L);
    }

    private void scan() {
        World world = Bukkit.getWorlds().isEmpty() ? null : Bukkit.getWorlds().get(0);
        if (world == null) return;
        Location center = world.getSpawnLocation();
        for (Player p : Bukkit.getOnlinePlayers()) {
            if (p.getWorld().equals(world)) {
                center = p.getLocation();
                break;
            }
        }
        int minX = center.getBlockX() - RADIUS;
        int minZ = center.getBlockZ() - RADIUS;
        BufferedImage img = new BufferedImage(SIZE, SIZE, BufferedImage.TYPE_INT_ARGB);

        for (int px = 0; px < SIZE; px++) {
            int wx = minX + px * STEP;
            int prevY = Integer.MIN_VALUE;
            for (int pz = 0; pz < SIZE; pz++) {
                int wz = minZ + pz * STEP;
                Block block = world.getHighestBlockAt(wx, wz);
                int y = block.getY();
                int rgb = colorFor(block.getType());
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

        Path outDir = getServer().getWorldContainer().toPath().resolve("minepanel-map");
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
            getLogger().warning("Failed to write terrain map snapshot: " + err.getMessage());
        }
    }

    private static int colorFor(Material m) {
        String n = m.name();
        if (n.contains("WATER")) return 0x2F5DAA;
        if (n.contains("LAVA")) return 0xD95B16;
        if (n.contains("SNOW") || n.contains("ICE")) return 0xE6EEF5;
        if (n.contains("SAND")) return 0xD8CA8F;
        if (n.contains("GRASS") || n.contains("MOSS") || n.contains("AZALEA")) return 0x5C9E42;
        if (n.contains("LEAVES") || n.contains("VINE")) return 0x3D7A2E;
        if (n.contains("LOG") || n.contains("WOOD") || n.contains("PLANK")) return 0x7D5A36;
        if (n.contains("STONE") || n.contains("GRAVEL") || n.contains("COBBLESTONE") || n.contains("DEEPSLATE")) return 0x7E828A;
        if (n.contains("DIRT") || n.contains("PODZOL") || n.contains("MUD")) return 0x866043;
        if (n.contains("TERRACOTTA")) return 0xB86A4D;
        return 0x4A5568;
    }

    private static int clamp(int v) {
        return Math.max(0, Math.min(255, v));
    }
}
