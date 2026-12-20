package dev.minepanel.auth.common;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

public final class Wire {
    private Wire() {}

    public static String buildPrompt(AuthConfig cfg, String uuid, String challenge) {
        JsonObject obj = new JsonObject();
        obj.addProperty("server_id", cfg.serverId());
        obj.addProperty("public_url", cfg.publicUrl());
        obj.addProperty("uuid", uuid);
        obj.addProperty("challenge", challenge);
        return obj.toString();
    }

    public static String buildLoginBody(JsonObject prompt, String email, String password) {
        JsonObject body = prompt.deepCopy();
        body.remove("public_url");
        body.addProperty("email", email);
        body.addProperty("password", password);
        return body.toString();
    }

    public static String buildTicketPayload(String ticket) {
        JsonObject obj = new JsonObject();
        obj.addProperty("ticket", ticket);
        return obj.toString();
    }

    public static String extractTicket(String json) {
        return JsonParser.parseString(json).getAsJsonObject().get("ticket").getAsString();
    }
}
