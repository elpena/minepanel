package dev.minepanel.auth.common;

import java.net.URI;

public final class Endpoints {
    private Endpoints() {}

    public static URI loginEndpoint(String publicUrl) {
        URI base = URI.create(publicUrl);
        if (!"https".equals(base.getScheme())
            || base.getHost() == null
            || base.getRawUserInfo() != null
            || base.getRawQuery() != null
            || base.getRawFragment() != null
            || !(base.getPath().isEmpty() || base.getPath().equals("/"))) {
            throw new IllegalArgumentException("Authentication requires an HTTPS origin");
        }
        return base.resolve("/api/auth/login");
    }
}
