package dev.minepanel.auth;

import java.util.Objects;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.ResourceLocation;

public record TicketPayload(String json) implements CustomPacketPayload {
    public static final Type<TicketPayload> ID = new Type<>(
        Objects.requireNonNull(ResourceLocation.tryBuild("minepanel", "ticket"))
    );
    public static final StreamCodec<FriendlyByteBuf, TicketPayload> CODEC = StreamCodec.of(
        (buf, value) -> buf.writeUtf(value.json, 8192),
        buf -> new TicketPayload(buf.readUtf(8192))
    );

    @Override
    public Type<? extends CustomPacketPayload> type() {
        return ID;
    }
}
