package dev.minepanel.auth;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import dev.minepanel.auth.common.AuthApi;
import dev.minepanel.auth.common.AuthConfig;
import dev.minepanel.auth.common.Wire;
import io.papermc.paper.event.player.AsyncChatEvent;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import net.kyori.adventure.text.Component;
import org.bukkit.Bukkit;
import org.bukkit.GameMode;
import org.bukkit.GameRule;
import org.bukkit.Location;
import org.bukkit.World;
import org.bukkit.WorldCreator;
import org.bukkit.entity.Entity;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.entity.EntityDamageByEntityEvent;
import org.bukkit.event.entity.EntityDamageEvent;
import org.bukkit.event.entity.EntityPickupItemEvent;
import org.bukkit.event.inventory.InventoryClickEvent;
import org.bukkit.event.inventory.InventoryDragEvent;
import org.bukkit.event.player.PlayerCommandPreprocessEvent;
import org.bukkit.event.player.PlayerDropItemEvent;
import org.bukkit.event.player.PlayerInteractEntityEvent;
import org.bukkit.event.player.PlayerInteractEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.event.player.PlayerMoveEvent;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.event.player.PlayerTeleportEvent;
import org.bukkit.generator.ChunkGenerator;
import org.bukkit.plugin.java.JavaPlugin;
import org.bukkit.plugin.messaging.PluginMessageListener;
import org.spigotmc.event.player.PlayerSpawnLocationEvent;

/** Paper adapter (1.20.1+): players wait in a separate empty world until their ticket is redeemed. */
public final class MinePanelPlugin extends JavaPlugin implements Listener, PluginMessageListener {
    private AuthApi api;
    private World quarantine;
    private final ConcurrentMap<UUID, Pending> pending = new ConcurrentHashMap<>();

    private static final class Pending {
        final Location origin;
        final GameMode mode;
        String challenge;
        boolean verifying;

        Pending(Location origin, GameMode mode) {
            this.origin = origin;
            this.mode = mode;
        }
    }

    @Override
    public void onEnable() {
        try {
            api = new AuthApi(AuthConfig.load());
            if (!Bukkit.getOnlineMode() || !Bukkit.hasWhitelist()) {
                throw new IllegalStateException("Online mode and whitelist are mandatory");
            }
            quarantine = new WorldCreator("minepanel-auth-lobby").generator(new ChunkGenerator() {
                @Override public boolean shouldGenerateNoise() { return false; }
                @Override public boolean shouldGenerateSurface() { return false; }
                @Override public boolean shouldGenerateCaves() { return false; }
                @Override public boolean shouldGenerateDecorations() { return false; }
                @Override public boolean shouldGenerateMobs() { return false; }
                @Override public boolean shouldGenerateStructures() { return false; }
            }).generateStructures(false).createWorld();
            if (quarantine == null) {
                throw new IllegalStateException("Could not create authentication lobby");
            }
            quarantine.setGameRule(GameRule.DO_MOB_SPAWNING, false);
            quarantine.setGameRule(GameRule.DO_DAYLIGHT_CYCLE, false);
            getServer().getPluginManager().registerEvents(this, this);
            getServer().getMessenger().registerOutgoingPluginChannel(this, "minepanel:prompt");
            getServer().getMessenger().registerIncomingPluginChannel(this, "minepanel:ticket", this);
        } catch (Exception e) {
            getLogger().severe("Authentication initialization failed. Shutting down to protect the world.");
            getServer().shutdown();
        }
    }

    @EventHandler(priority = EventPriority.HIGHEST)
    public void spawn(PlayerSpawnLocationEvent event) {
        Player p = event.getPlayer();
        Location origin = event.getSpawnLocation();
        if (origin.getWorld().equals(quarantine)) {
            origin = Bukkit.getWorlds().get(0).getSpawnLocation();
        }
        try {
            Path record = Path.of("config/minepanel-origins", p.getUniqueId() + ".json");
            Pending state;
            if (Files.exists(record)) {
                JsonObject saved = JsonParser.parseString(Files.readString(record)).getAsJsonObject();
                World world = Bukkit.getWorld(UUID.fromString(saved.get("world").getAsString()));
                if (world == null) {
                    throw new IllegalStateException("Original world missing");
                }
                state = new Pending(
                    new Location(
                        world,
                        saved.get("x").getAsDouble(),
                        saved.get("y").getAsDouble(),
                        saved.get("z").getAsDouble(),
                        saved.get("yaw").getAsFloat(),
                        saved.get("pitch").getAsFloat()
                    ),
                    GameMode.valueOf(saved.get("mode").getAsString())
                );
            } else {
                state = new Pending(origin, p.getGameMode());
                JsonObject saved = new JsonObject();
                saved.addProperty("world", origin.getWorld().getUID().toString());
                saved.addProperty("x", origin.getX());
                saved.addProperty("y", origin.getY());
                saved.addProperty("z", origin.getZ());
                saved.addProperty("yaw", origin.getYaw());
                saved.addProperty("pitch", origin.getPitch());
                saved.addProperty("mode", state.mode.name());
                Files.createDirectories(record.getParent());
                Path tmp = record.resolveSibling(record.getFileName() + ".tmp");
                Files.writeString(tmp, saved.toString());
                Files.move(tmp, record, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            }
            pending.put(p.getUniqueId(), state);
        } catch (Exception error) {
            getLogger().severe("Could not persist authentication recovery state; refusing login.");
            p.kick(Component.text("Authentication recovery state unavailable."));
            return;
        }
        event.setSpawnLocation(new Location(quarantine, 0.5, 100, 0.5));
    }

    @EventHandler(priority = EventPriority.LOWEST)
    public void join(PlayerJoinEvent event) {
        Player player = event.getPlayer();
        UUID uuid = player.getUniqueId();
        Pending state = pending.get(uuid);
        if (state == null) {
            player.kick(Component.text("Authentication gate unavailable."));
            return;
        }
        player.setGameMode(GameMode.SPECTATOR);
        event.joinMessage(null);
        getServer().getScheduler().runTaskLater(this, () -> {
            if (pending.get(uuid) == state) {
                player.kick(Component.text("Install the MinePanel Fabric client mod and authenticate to join."));
            }
        }, 1800);
        api.requestChallenge(uuid.toString()).whenComplete((nonce, error) -> getServer().getScheduler().runTask(this, () -> {
            if (pending.get(uuid) != state || !player.isOnline()) return;
            if (error != null) {
                player.kick(Component.text("Not whitelisted or authentication service unavailable."));
                return;
            }
            state.challenge = nonce;
            String promptJson = Wire.buildPrompt(api.config(), uuid.toString(), nonce);
            getServer().getScheduler().runTaskLater(this, () -> {
                if (pending.get(uuid) == state) {
                    player.sendPluginMessage(this, "minepanel:prompt", encode(promptJson));
                }
            }, 20);
        }));
    }

    @Override
    public void onPluginMessageReceived(String channel, Player player, byte[] bytes) {
        Pending state = pending.get(player.getUniqueId());
        if (state == null || state.challenge == null || state.verifying) return;
        state.verifying = true;
        try {
            String ticket = Wire.extractTicket(decode(bytes));
            api.redeemTicket(player.getUniqueId().toString(), state.challenge, ticket)
                .whenComplete((result, error) -> getServer().getScheduler().runTask(this, () -> {
                    if (pending.get(player.getUniqueId()) != state || !player.isOnline()) return;
                    if (error != null) {
                        player.kick(Component.text("MinePanel authentication failed."));
                        return;
                    }
                    pending.remove(player.getUniqueId());
                    player.setGameMode(state.mode);
                    player.teleport(state.origin);
                    clearOrigin(player.getUniqueId());
                    player.sendMessage(Component.text("Authenticated. Welcome to the server."));
                }));
        } catch (Exception e) {
            player.kick(Component.text("Invalid authentication payload."));
        }
    }

    private boolean blocked(Entity p) {
        return pending.containsKey(p.getUniqueId());
    }

    @EventHandler(priority = EventPriority.HIGHEST)
    public void move(PlayerMoveEvent e) {
        if (blocked(e.getPlayer()) && e.hasChangedPosition()) e.setTo(e.getFrom());
    }

    @EventHandler(priority = EventPriority.HIGHEST)
    public void teleport(PlayerTeleportEvent e) {
        if (blocked(e.getPlayer()) && !e.getTo().getWorld().equals(quarantine)) e.setCancelled(true);
    }

    @EventHandler public void interact(PlayerInteractEvent e) { if (blocked(e.getPlayer())) e.setCancelled(true); }
    @EventHandler public void interactEntity(PlayerInteractEntityEvent e) { if (blocked(e.getPlayer())) e.setCancelled(true); }
    @EventHandler public void damage(EntityDamageEvent e) { if (blocked(e.getEntity())) e.setCancelled(true); }
    @EventHandler public void attack(EntityDamageByEntityEvent e) { if (blocked(e.getDamager())) e.setCancelled(true); }
    @EventHandler public void drop(PlayerDropItemEvent e) { if (blocked(e.getPlayer())) e.setCancelled(true); }
    @EventHandler public void pickup(EntityPickupItemEvent e) { if (blocked(e.getEntity())) e.setCancelled(true); }
    @EventHandler public void inventory(InventoryClickEvent e) { if (blocked(e.getWhoClicked())) e.setCancelled(true); }
    @EventHandler public void drag(InventoryDragEvent e) { if (blocked(e.getWhoClicked())) e.setCancelled(true); }
    @EventHandler public void command(PlayerCommandPreprocessEvent e) { if (blocked(e.getPlayer())) e.setCancelled(true); }
    @EventHandler public void chat(AsyncChatEvent e) { if (blocked(e.getPlayer())) e.setCancelled(true); }

    @EventHandler
    public void quit(PlayerQuitEvent e) {
        Pending state = pending.remove(e.getPlayer().getUniqueId());
        if (state != null) {
            e.quitMessage(null);
            e.getPlayer().setGameMode(state.mode);
            e.getPlayer().teleport(state.origin);
            clearOrigin(e.getPlayer().getUniqueId());
        }
    }

    private void clearOrigin(UUID uuid) {
        try {
            Files.deleteIfExists(Path.of("config/minepanel-origins", uuid + ".json"));
        } catch (IOException e) {
            getLogger().warning("Could not clear authentication recovery record.");
        }
    }

    @Override
    public void onDisable() {
        for (UUID uuid : new ArrayList<>(pending.keySet())) {
            Player p = Bukkit.getPlayer(uuid);
            if (p != null) p.kick(Component.text("Authentication service stopped."));
        }
        pending.clear();
    }

    private static byte[] encode(String text) {
        byte[] data = text.getBytes(StandardCharsets.UTF_8);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        int length = data.length;
        do {
            int b = length & 127;
            length >>>= 7;
            out.write(length == 0 ? b : b | 128);
        } while (length != 0);
        out.writeBytes(data);
        return out.toByteArray();
    }

    private static String decode(byte[] bytes) {
        int size = 0, shift = 0, index = 0;
        for (;;) {
            if (index >= bytes.length || shift >= 35) throw new IllegalArgumentException();
            int b = bytes[index++] & 255;
            size |= (b & 127) << shift;
            if ((b & 128) == 0) break;
            shift += 7;
        }
        if (size < 0 || size > 8192 || bytes.length - index != size) throw new IllegalArgumentException();
        return new String(bytes, index, size, StandardCharsets.UTF_8);
    }
}
