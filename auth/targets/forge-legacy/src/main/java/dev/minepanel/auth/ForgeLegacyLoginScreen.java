package dev.minepanel.auth;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import dev.minepanel.auth.common.Endpoints;
import dev.minepanel.auth.common.Wire;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.Style;
import net.minecraft.util.FormattedCharSequence;

public final class ForgeLegacyLoginScreen extends Screen {
    private final Screen previous;
    private final JsonObject prompt;
    private final URI endpoint;
    private EditBox email;
    private EditBox password;
    private Button submit;
    private String status = "Use your server account, never your Microsoft password.";

    private ForgeLegacyLoginScreen(String json) {
        super(Component.literal("Server authentication"));
        this.previous = Minecraft.getInstance().screen;
        this.prompt = JsonParser.parseString(json).getAsJsonObject();
        this.endpoint = Endpoints.loginEndpoint(this.prompt.get("public_url").getAsString());
    }

    static void open(String json) {
        Minecraft mc = Minecraft.getInstance();
        try {
            mc.setScreen(new ForgeLegacyLoginScreen(json));
        } catch (Exception e) {
            if (mc.getConnection() != null) {
                mc.getConnection().getConnection().disconnect(Component.literal("Invalid MinePanel HTTPS endpoint."));
            }
        }
    }

    @Override
    protected void init() {
        int x = this.width / 2 - 140;
        int y = this.height / 2 - 45;
        this.email = new EditBox(this.font, x, y, 280, 20, Component.literal("Email"));
        this.email.setMaxLength(254);
        this.email.setHint(Component.literal("Email"));
        this.addRenderableWidget(this.email);

        this.password = new EditBox(this.font, x, y + 30, 280, 20, Component.literal("Password"));
        this.password.setMaxLength(256);
        this.password.setHint(Component.literal("Server password"));
        this.password.setFormatter((value, start) -> FormattedCharSequence.forward("•".repeat(value.length()), Style.EMPTY));
        this.addRenderableWidget(this.password);

        this.submit = this.addRenderableWidget(
            Button.builder(Component.literal("Sign in to " + this.endpoint.getHost()), b -> login())
                .bounds(x, y + 65, 280, 20).build()
        );
        this.addRenderableWidget(
            Button.builder(Component.literal("Disconnect"), b -> onClose())
                .bounds(x, y + 95, 280, 20).build()
        );
        this.setInitialFocus(this.email);
    }

    private void login() {
        this.submit.active = false;
        this.status = "Authenticating…";
        String bodyStr = Wire.buildLoginBody(this.prompt, this.email.getValue(), this.password.getValue());
        this.password.setValue("");
        HttpRequest req = HttpRequest.newBuilder(this.endpoint)
            .timeout(Duration.ofSeconds(10))
            .header("Content-Type", "application/json")
            .POST(HttpRequest.BodyPublishers.ofString(bodyStr))
            .build();
        HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build()
            .sendAsync(req, HttpResponse.BodyHandlers.ofString())
            .whenComplete((result, error) -> this.minecraft.execute(() -> {
                if (this.minecraft.screen != this) return;
                if (error != null || result.statusCode() != 200) {
                    this.status = "Login failed. Check credentials or reconnect.";
                    this.submit.active = true;
                    return;
                }
                try {
                    String ticket = Wire.extractTicket(result.body());
                    MinePanelForgeLegacy.CHANNEL.sendToServer(new MinePanelForgeLegacy.Ticket(Wire.buildTicketPayload(ticket)));
                    this.minecraft.setScreen(this.previous);
                } catch (Exception e) {
                    this.status = "Invalid authentication response. Reconnect.";
                }
            }));
    }

    @Override
    public void tick() {
        if (this.previous != null) this.previous.tick();
    }

    @Override
    public boolean shouldCloseOnEsc() {
        return false;
    }

    @Override
    public void onClose() {
        if (this.password != null) this.password.setValue("");
        if (this.minecraft.getConnection() != null) {
            this.minecraft.getConnection().getConnection().disconnect(Component.literal("MinePanel login cancelled."));
        }
        this.minecraft.setScreen(new TitleScreen());
    }

    @Override
    public void render(GuiGraphics graphics, int mouseX, int mouseY, float delta) {
        graphics.fill(0, 0, this.width, this.height, 0xC0101010);
        super.render(graphics, mouseX, mouseY, delta);
        graphics.drawCenteredString(this.font, this.title, this.width / 2, this.height / 2 - 95, 0xFFFFFF);
        graphics.drawCenteredString(this.font, this.endpoint.getScheme() + "://" + this.endpoint.getAuthority(), this.width / 2, this.height / 2 - 75, 0xA4D49B);
        graphics.drawCenteredString(this.font, this.status, this.width / 2, this.height / 2 + 125, 0xBBBBBB);
    }
}
