package dev.minepanel.auth.common;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.nio.file.Files;
import java.nio.file.Path;

public record AuthConfig(String serverId, String serverSecret, String apiUrl, String publicUrl) {
    public static AuthConfig load() {
        return load(Path.of("config/minepanel-auth.json"));
    }

    public static AuthConfig load(Path path) {
        try {
            JsonObject obj = JsonParser.parseString(Files.readString(path)).getAsJsonObject();
            return new AuthConfig(
                obj.get("serverId").getAsString(),
                obj.get("serverSecret").getAsString(),
                obj.get("apiUrl").getAsString(),
                obj.get("publicUrl").getAsString()
            );
        } catch (Exception e) {
            throw new IllegalStateException("MinePanel server configuration missing; refusing startup", e);
        }
    }
}
