package dev.minepanel.auth.common;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;

public final class AuthApi {
    private final AuthConfig config;
    private final HttpClient http;

    public AuthApi(AuthConfig config) {
        this.config = config;
        this.http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
    }

    public AuthConfig config() {
        return config;
    }

    public CompletableFuture<String> requestChallenge(String uuid) {
        JsonObject body = new JsonObject();
        body.addProperty("uuid", uuid);
        return post("/challenge", body).thenApply(r -> r.get("challenge").getAsString());
    }

    public CompletableFuture<JsonObject> redeemTicket(String uuid, String challenge, String ticket) {
        JsonObject body = new JsonObject();
        body.addProperty("uuid", uuid);
        body.addProperty("challenge", challenge);
        body.addProperty("ticket", ticket);
        return post("/redeem", body);
    }

    public CompletableFuture<JsonObject> post(String route, JsonObject body) {
        HttpRequest req = HttpRequest.newBuilder(
                URI.create(config.apiUrl() + "/api/auth/" + config.serverId() + route))
            .timeout(Duration.ofSeconds(8))
            .header("Content-Type", "application/json")
            .header("X-Server-Key", config.serverSecret())
            .POST(HttpRequest.BodyPublishers.ofString(body.toString()))
            .build();
        return http.sendAsync(req, HttpResponse.BodyHandlers.ofString()).thenApply(res -> {
            if (res.statusCode() != 200) {
                throw new CompletionException(new IllegalStateException("Authentication rejected"));
            }
            return JsonParser.parseString(res.body()).getAsJsonObject();
        });
    }
}
