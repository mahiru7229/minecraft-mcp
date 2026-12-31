package dev.mcbuilder.bridge;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.concurrent.Executors;

public final class BridgeHttpServer {
    private static final Gson GSON = new GsonBuilder().disableHtmlEscaping().create();

    private final HttpServer server;
    private final String expectedToken;
    private final BridgeHandlers handlers;

    public BridgeHttpServer(int port, String expectedToken, BridgeHandlers handlers) throws IOException {
        this.expectedToken = expectedToken == null ? "" : expectedToken;
        this.handlers = handlers;
        this.server = HttpServer.create(new InetSocketAddress("127.0.0.1", port), 16);
        this.server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        this.server.createContext("/rpc", this::handleRpc);
        this.server.createContext("/health", this::handleHealth);
    }

    public void start() {
        server.start();
    }

    public void stop() {
        server.stop(1);
    }

    private void handleHealth(HttpExchange exchange) throws IOException {
        if (!"GET".equalsIgnoreCase(exchange.getRequestMethod())) {
            sendJson(exchange, 405, errorObj(null, -32600, "Method not allowed"));
            return;
        }
        if (!isAuthorized(exchange)) {
            sendJson(exchange, 401, errorObj(null, -32001, "Unauthorized"));
            return;
        }
        JsonObject res = handlers.handleHealth();
        sendJson(exchange, 200, res);
    }

    private void handleRpc(HttpExchange exchange) throws IOException {
        if (!"POST".equalsIgnoreCase(exchange.getRequestMethod())) {
            sendJson(exchange, 405, errorObj(null, -32600, "Method not allowed"));
            return;
        }
        if (!isAuthorized(exchange)) {
            sendJson(exchange, 401, errorObj(null, -32001, "Unauthorized"));
            return;
        }

        String body;
        try (InputStream in = exchange.getRequestBody()) {
            body = new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }

        JsonElement id = null;
        try {
            JsonObject req = JsonParser.parseString(body).getAsJsonObject();
            id = req.has("id") ? req.get("id") : null;
            String method = req.get("method").getAsString();
            JsonObject params = req.has("params") && req.get("params").isJsonObject()
                    ? req.getAsJsonObject("params")
                    : new JsonObject();

            JsonObject result = handlers.dispatch(method, params);
            JsonObject resp = new JsonObject();
            resp.addProperty("jsonrpc", "2.0");
            if (id != null) {
                resp.add("id", id);
            }
            resp.add("result", result);
            sendJson(exchange, 200, resp);
        } catch (IllegalArgumentException ex) {
            sendJson(exchange, 400, errorObj(id, -32602, ex.getMessage()));
        } catch (Exception ex) {
            McBuilderBridgeMod.LOGGER.error("[mcbuilder_bridge] RPC error", ex);
            sendJson(exchange, 500, errorObj(id, -32000, ex.getClass().getSimpleName() + ": " + ex.getMessage()));
        }
    }

    private boolean isAuthorized(HttpExchange exchange) {
        if (expectedToken.isEmpty()) {
            return false;
        }
        String header = exchange.getRequestHeaders().getFirst("Authorization");
        if (header == null || !header.startsWith("Bearer ")) {
            return false;
        }
        String provided = header.substring("Bearer ".length()).trim();
        return MessageDigest.isEqual(
                provided.getBytes(StandardCharsets.UTF_8),
                expectedToken.getBytes(StandardCharsets.UTF_8));
    }

    private static JsonObject errorObj(JsonElement id, int code, String message) {
        JsonObject err = new JsonObject();
        err.addProperty("code", code);
        err.addProperty("message", message == null ? "Unknown error" : message);
        JsonObject resp = new JsonObject();
        resp.addProperty("jsonrpc", "2.0");
        if (id != null) {
            resp.add("id", id);
        }
        resp.add("error", err);
        return resp;
    }

    private static void sendJson(HttpExchange exchange, int status, JsonObject payload) throws IOException {
        byte[] bytes = GSON.toJson(payload).getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, bytes.length);
        try (OutputStream out = exchange.getResponseBody()) {
            out.write(bytes);
        }
    }
}
