package dev.mcbuilder.bridge;

import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.server.MinecraftServer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;

public final class McBuilderBridgeMod implements DedicatedServerModInitializer {
    public static final String MOD_ID = "mcbuilder_bridge";
    public static final Logger LOGGER = LoggerFactory.getLogger(MOD_ID);

    private BridgeHttpServer httpServer;
    private BridgeHandlers handlers;

    @Override
    public void onInitializeServer() {
        int port = parseIntEnv("MCBUILDER_BRIDGE_PORT", 18765);
        String token = System.getenv().getOrDefault("MCBUILDER_BRIDGE_TOKEN", "");
        boolean allowChunkGen = Boolean.parseBoolean(
                System.getenv().getOrDefault("MCBUILDER_ALLOW_CHUNK_GEN", "true"));

        if (token.isEmpty()) {
            LOGGER.warn("[mcbuilder_bridge] MCBUILDER_BRIDGE_TOKEN is empty; rejecting RPC requests until set.");
        }

        ServerLifecycleEvents.SERVER_STARTED.register(server -> startBridge(server, port, token, allowChunkGen));
        ServerLifecycleEvents.SERVER_STOPPING.register(server -> stopBridge());
        ServerTickEvents.END_SERVER_TICK.register(srv -> {
            if (handlers != null) {
                handlers.onEndServerTick(srv);
            }
        });
    }

    private void startBridge(MinecraftServer server, int port, String token, boolean allowChunkGen) {
        try {
            handlers = new BridgeHandlers(server, allowChunkGen);
            httpServer = new BridgeHttpServer(port, token, handlers);
            httpServer.start();
            LOGGER.info("[mcbuilder_bridge] Listening on http://127.0.0.1:{}/rpc", port);
        } catch (IOException ex) {
            LOGGER.error("[mcbuilder_bridge] Failed to start loopback RPC server on port {}", port, ex);
        }
    }

    private void stopBridge() {
        handlers = null;
        if (httpServer != null) {
            httpServer.stop();
            httpServer = null;
            LOGGER.info("[mcbuilder_bridge] Loopback RPC server stopped.");
        }
    }

    private static int parseIntEnv(String key, int fallback) {
        String raw = System.getenv(key);
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            return Integer.parseInt(raw.trim());
        } catch (NumberFormatException ignored) {
            return fallback;
        }
    }
}
