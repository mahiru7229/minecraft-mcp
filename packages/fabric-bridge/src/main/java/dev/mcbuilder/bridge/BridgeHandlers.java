package dev.mcbuilder.bridge;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import net.minecraft.SharedConstants;
import net.minecraft.commands.CommandSource;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.Registry;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.packs.PackType;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.trading.Merchant;
import net.minecraft.world.item.trading.MerchantOffer;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.lighting.LevelLightEngine;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.scores.Objective;
import net.minecraft.world.scores.Scoreboard;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

public final class BridgeHandlers {
    private static final int MAX_READ_VOLUME = 128 * 128 * 128;
    private static final int MAX_PLACE_BLOCKS = 100_000;
    private static final int MAX_CHUNK_GEN_COUNT = 256;
    private static final Pattern LOCATE_COORDS_PATTERN = Pattern.compile("\\[\\s*(-?\\d+)\\s*,\\s*(-?\\d+|~)\\s*,\\s*(-?\\d+)\\s*\\]");

    private static final class TickWaiter {
        int remaining;
        long lastTickEndNanos;
        final List<Long> tickDurationsNanos = new ArrayList<>();
        final CompletableFuture<List<Long>> future = new CompletableFuture<>();

        TickWaiter(int ticks) {
            this.remaining = ticks;
            this.lastTickEndNanos = System.nanoTime();
        }
    }

    private final MinecraftServer server;
    private final boolean allowChunkGen;
    private final CopyOnWriteArrayList<TickWaiter> tickWaiters = new CopyOnWriteArrayList<>();

    public BridgeHandlers(MinecraftServer server, boolean allowChunkGen) {
        this.server = server;
        this.allowChunkGen = allowChunkGen;
    }

    public void onEndServerTick(MinecraftServer srv) {
        if (tickWaiters.isEmpty()) return;
        long now = System.nanoTime();
        long avgTickNanos = srv.getAverageTickTimeNanos();
        for (TickWaiter w : tickWaiters) {
            long wallDelta = Math.max(0L, now - w.lastTickEndNanos);
            w.lastTickEndNanos = now;
            w.tickDurationsNanos.add(avgTickNanos > 0 ? avgTickNanos : wallDelta);
            w.remaining--;
            if (w.remaining <= 0) {
                tickWaiters.remove(w);
                w.future.complete(w.tickDurationsNanos);
            }
        }
    }

    public JsonObject dispatch(String method, JsonObject params) {
        return switch (method) {
            case "health" -> handleHealth();
            case "server_status" -> onMainThread(this::handleServerStatus);
            case "registry_query" -> onMainThread(() -> handleRegistryQuery(params));
            case "datapack_validate" -> handleDatapackValidate(params);
            case "sandbox_ensure_chunks" -> handleEnsureChunks(params);
            case "world_read_region" -> onMainThread(() -> handleReadRegion(params));
            case "world_place_blocks" -> onMainThread(() -> handlePlaceBlocks(params));
            case "world_place_structure" -> onMainThread(() -> handlePlaceStructure(params));
            case "world_place_jigsaw" -> onMainThread(() -> handlePlaceJigsaw(params));
            case "world_locate" -> onMainThread(() -> handleLocate(params));
            case "run_command" -> onMainThread(() -> handleRunCommand(params));
            case "sandbox_run_commands" -> handleRunCommands(params);
            case "sandbox_inspect_entities" -> onMainThread(() -> handleInspectEntities(params));
            default -> throw new IllegalArgumentException("Unknown RPC method: " + method);
        };
    }

    public JsonObject handleHealth() {
        JsonObject out = new JsonObject();
        out.addProperty("ok", true);
        out.addProperty("mc_version", SharedConstants.getCurrentVersion().name());
        out.addProperty("data_version", SharedConstants.getCurrentVersion().dataVersion().version());
        out.addProperty("pack_format", SharedConstants.getCurrentVersion().packVersion(PackType.SERVER_DATA).toString());
        out.addProperty("java_version", System.getProperty("java.version"));
        out.addProperty("allow_chunk_gen", allowChunkGen);
        return out;
    }

    private JsonObject handleServerStatus() {
        JsonObject out = handleHealth();
        ServerLevel overworld = server.overworld();
        out.addProperty("seed", overworld.getSeed());
        out.addProperty("dimension", overworld.dimension().identifier().toString());
        out.addProperty("min_y", overworld.getMinY());
        out.addProperty("max_y", overworld.getMaxY());
        out.addProperty("sea_level", overworld.getSeaLevel());
        out.addProperty("tick_count", server.getTickCount());
        out.addProperty("loaded_blocks", BuiltInRegistries.BLOCK.size());
        JsonArray dims = new JsonArray();
        for (ResourceKey<Level> key : server.levelKeys()) {
            dims.add(key.identifier().toString());
        }
        out.add("dimensions", dims);
        return out;
    }

    private JsonObject handleRegistryQuery(JsonObject params) {
        String category = getString(params, "category", "summary");
        String query = getString(params, "query", "").toLowerCase(Locale.ROOT);
        int limit = Math.min(getInt(params, "limit", 2000), 10000);

        JsonObject out = new JsonObject();
        out.addProperty("category", category);
        out.addProperty("mc_version", SharedConstants.getCurrentVersion().name());
        out.addProperty("pack_format", SharedConstants.getCurrentVersion().packVersion(PackType.SERVER_DATA).toString());

        Registry<Biome> biomeReg = server.registryAccess().lookupOrThrow(Registries.BIOME);
        Registry<?> structReg = server.registryAccess().lookupOrThrow(Registries.STRUCTURE);
        Registry<?> enchReg = server.registryAccess().lookupOrThrow(Registries.ENCHANTMENT);
        var lootOpt = server.reloadableRegistries().lookup().lookup(Registries.LOOT_TABLE);

        if ("summary".equals(category)) {
            out.addProperty("block_count", BuiltInRegistries.BLOCK.size());
            out.addProperty("biome_count", biomeReg.size());
            out.addProperty("structure_count", structReg.size());
            out.addProperty("entity_count", BuiltInRegistries.ENTITY_TYPE.size());
            out.addProperty("item_count", BuiltInRegistries.ITEM.size());
            out.addProperty("enchantment_count", enchReg.size());
            out.addProperty("sound_count", BuiltInRegistries.SOUND_EVENT.size());
            out.addProperty("particle_count", BuiltInRegistries.PARTICLE_TYPE.size());
            out.addProperty("loot_table_count", lootOpt.map(l -> (int) l.listElementIds().count()).orElse(0));
            return out;
        }

        JsonArray items = new JsonArray();
        if ("blocks".equals(category)) {
            int added = 0;
            for (Identifier id : BuiltInRegistries.BLOCK.keySet()) {
                String key = id.toString();
                if (!query.isEmpty() && !key.toLowerCase(Locale.ROOT).contains(query)) continue;
                Block block = BuiltInRegistries.BLOCK.getValue(id);
                JsonObject obj = new JsonObject();
                obj.addProperty("id", key);
                obj.addProperty("default_state", formatBlockState(block.defaultBlockState()));
                JsonObject propsObj = new JsonObject();
                for (Property<?> p : block.getStateDefinition().getProperties()) {
                    JsonArray vals = new JsonArray();
                    for (Comparable<?> v : p.getPossibleValues()) {
                        vals.add(v.toString().toLowerCase(Locale.ROOT));
                    }
                    propsObj.add(p.getName(), vals);
                }
                obj.add("properties", propsObj);
                obj.addProperty("has_collision", !block.defaultBlockState().getCollisionShape(server.overworld(), BlockPos.ZERO).isEmpty());
                items.add(obj);
                if (++added >= limit) break;
            }
        } else if ("biomes".equals(category)) {
            collectIds(biomeReg.keySet(), query, limit, items);
        } else if ("structures".equals(category)) {
            collectIds(structReg.keySet(), query, limit, items);
        } else if ("entities".equals(category)) {
            collectIds(BuiltInRegistries.ENTITY_TYPE.keySet(), query, limit, items);
        } else if ("sounds".equals(category)) {
            collectIds(BuiltInRegistries.SOUND_EVENT.keySet(), query, limit, items);
        } else if ("particles".equals(category)) {
            collectIds(BuiltInRegistries.PARTICLE_TYPE.keySet(), query, limit, items);
        } else if ("items".equals(category)) {
            int added = 0;
            for (Identifier id : BuiltInRegistries.ITEM.keySet()) {
                String key = id.toString();
                if (!query.isEmpty() && !key.toLowerCase(Locale.ROOT).contains(query)) continue;
                Item item = BuiltInRegistries.ITEM.getValue(id);
                JsonObject obj = new JsonObject();
                obj.addProperty("id", key);
                JsonArray comps = new JsonArray();
                for (DataComponentType<?> ct : item.components().keySet()) {
                    Identifier cId = BuiltInRegistries.DATA_COMPONENT_TYPE.getKey(ct);
                    if (cId != null) comps.add(cId.toString());
                }
                obj.add("components", comps);
                items.add(obj);
                if (++added >= limit) break;
            }
        } else if ("enchantments".equals(category)) {
            int added = 0;
            for (Identifier id : enchReg.keySet()) {
                String key = id.toString();
                if (!query.isEmpty() && !key.toLowerCase(Locale.ROOT).contains(query)) continue;
                JsonObject obj = new JsonObject();
                obj.addProperty("id", key);
                JsonArray tagsArr = new JsonArray();
                enchReg.getTags().forEach(named -> {
                    boolean contains = named.stream().anyMatch(h -> h.unwrapKey().map(k -> k.identifier().equals(id)).orElse(false));
                    if (contains) tagsArr.add("#" + named.key().location());
                });
                obj.add("tags", tagsArr);
                items.add(obj);
                if (++added >= limit) break;
            }
        } else if ("tags".equals(category)) {
            String tq = query.startsWith("#") ? query.substring(1) : query;
            collectRegistryTags("block", BuiltInRegistries.BLOCK, tq, limit, items);
            collectRegistryTags("item", BuiltInRegistries.ITEM, tq, limit, items);
            collectRegistryTags("entity_type", BuiltInRegistries.ENTITY_TYPE, tq, limit, items);
            collectRegistryTags("biome", biomeReg, tq, limit, items);
            collectRegistryTags("structure", structReg, tq, limit, items);
            collectRegistryTags("enchantment", enchReg, tq, limit, items);
        } else if ("loot_tables".equals(category)) {
            if (lootOpt.isPresent()) {
                int added = 0;
                for (var rk : lootOpt.get().listElementIds().toList()) {
                    String key = rk.identifier().toString();
                    if (!query.isEmpty() && !key.toLowerCase(Locale.ROOT).contains(query)) continue;
                    items.add(key);
                    if (++added >= limit) break;
                }
            }
        } else {
            throw new IllegalArgumentException("Unsupported registry category: " + category);
        }
        out.add("items", items);
        out.addProperty("count", items.size());
        return out;
    }

    private static void collectIds(Iterable<Identifier> keys, String query, int limit, JsonArray out) {
        int added = 0;
        for (Identifier id : keys) {
            String key = id.toString();
            if (!query.isEmpty() && !key.toLowerCase(Locale.ROOT).contains(query)) continue;
            out.add(key);
            if (++added >= limit) break;
        }
    }

    private static <T> void collectRegistryTags(String regName, Registry<T> reg, String query, int limit, JsonArray out) {
        if (out.size() >= limit) return;
        for (var named : reg.getTags().toList()) {
            String tagId = named.key().location().toString();
            if (!query.isEmpty() && !tagId.toLowerCase(Locale.ROOT).contains(query)) continue;
            JsonObject obj = new JsonObject();
            obj.addProperty("registry", regName);
            obj.addProperty("tag", "#" + tagId);
            obj.addProperty("entries_count", named.size());
            out.add(obj);
            if (out.size() >= limit) break;
        }
    }

    private JsonObject handleDatapackValidate(JsonObject params) {
        String packPathStr = getString(params, "pack_path", "");
        if (packPathStr.isEmpty()) {
            throw new IllegalArgumentException("pack_path is required");
        }
        Path packPath = Path.of(packPathStr).toAbsolutePath().normalize();
        JsonObject out = new JsonObject();
        JsonArray errors = new JsonArray();
        int jsonChecked = 0;

        if (!Files.isDirectory(packPath)) {
            errors.add(diag("DP_MISSING", "ERROR", packPath.toString(), "Datapack directory does not exist"));
            out.addProperty("ok", false);
            out.add("diagnostics", errors);
            return out;
        }

        Path mcmeta = packPath.resolve("pack.mcmeta");
        if (!Files.isRegularFile(mcmeta)) {
            errors.add(diag("DP_NO_MCMETA", "ERROR", mcmeta.toString(), "Missing pack.mcmeta"));
        } else {
            validateJsonFile(mcmeta, errors);
            jsonChecked++;
        }

        try (Stream<Path> walk = Files.walk(packPath)) {
            List<Path> jsonFiles = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).toList();
            for (Path jf : jsonFiles) {
                validateJsonFile(jf, errors);
                jsonChecked++;
            }
        } catch (IOException ex) {
            errors.add(diag("DP_IO_ERROR", "ERROR", packPath.toString(), ex.getMessage()));
        }

        out.addProperty("ok", errors.isEmpty());
        out.addProperty("json_checked", jsonChecked);
        out.add("diagnostics", errors);
        return out;
    }

    private void validateJsonFile(Path file, JsonArray errors) {
        try {
            String text = Files.readString(file, StandardCharsets.UTF_8);
            JsonElement parsed = JsonParser.parseString(text);
            if (!parsed.isJsonObject() && !parsed.isJsonArray()) {
                errors.add(diag("DP_JSON_ROOT", "ERROR", file.toString(), "JSON root must be object or array"));
            }
        } catch (Exception ex) {
            errors.add(diag("DP_JSON_SYNTAX", "ERROR", file.toString(), ex.getMessage()));
        }
    }

    private JsonObject handleEnsureChunks(JsonObject params) {
        if (!allowChunkGen) {
            throw new IllegalArgumentException("Chunk generation disabled on this bridge instance");
        }
        final String dim = getString(params, "dimension", "minecraft:overworld");
        int cx1 = Math.floorDiv(getInt(params, "x1", 0), 16);
        int cz1 = Math.floorDiv(getInt(params, "z1", 0), 16);
        int cx2 = Math.floorDiv(getInt(params, "x2", 0), 16);
        int cz2 = Math.floorDiv(getInt(params, "z2", 0), 16);

        final int minCx = Math.min(cx1, cx2), maxCx = Math.max(cx1, cx2);
        final int minCz = Math.min(cz1, cz2), maxCz = Math.max(cz1, cz2);
        int total = (maxCx - minCx + 1) * (maxCz - minCz + 1);
        if (total > MAX_CHUNK_GEN_COUNT) {
            throw new IllegalArgumentException("Requested chunk count " + total + " exceeds cap " + MAX_CHUNK_GEN_COUNT);
        }

        JsonObject out = onMainThread(() -> {
            ServerLevel level = resolveLevel(dim);
            ServerChunkCache cache = level.getChunkSource();
            int loaded = 0;
            for (int cz = minCz; cz <= maxCz; cz++) {
                for (int cx = minCx; cx <= maxCx; cx++) {
                    level.setChunkForced(cx, cz, true);
                    cache.getChunk(cx, cz, ChunkStatus.FULL, true);
                    loaded++;
                }
            }
            JsonObject res = new JsonObject();
            res.addProperty("ok", true);
            res.addProperty("chunks_ensured", loaded);
            res.addProperty("dimension", level.dimension().identifier().toString());
            return res;
        });

        boolean entitiesLoaded = false;
        for (int attempt = 0; attempt < 20; attempt++) {
            JsonObject chk = onMainThread(() -> {
                ServerLevel level = resolveLevel(dim);
                boolean ready = true;
                for (int cz = minCz; cz <= maxCz && ready; cz++) {
                    for (int cx = minCx; cx <= maxCx; cx++) {
                        if (!level.areEntitiesLoaded(ChunkPos.pack(cx, cz))) {
                            ready = false;
                            break;
                        }
                    }
                }
                JsonObject r = new JsonObject();
                r.addProperty("ready", ready);
                return r;
            });
            if (chk.get("ready").getAsBoolean()) {
                entitiesLoaded = true;
                break;
            }
            TickWaiter waiter = new TickWaiter(1);
            tickWaiters.add(waiter);
            try {
                waiter.future.get(5, TimeUnit.SECONDS);
            } catch (Exception ex) {
                tickWaiters.remove(waiter);
                break;
            }
        }
        out.addProperty("entities_loaded", entitiesLoaded);
        return out;
    }

    private JsonObject handleReadRegion(JsonObject params) {
        ServerLevel level = resolveLevel(getString(params, "dimension", "minecraft:overworld"));
        int x1 = getInt(params, "x1", 0), y1 = getInt(params, "y1", 60), z1 = getInt(params, "z1", 0);
        int x2 = getInt(params, "x2", x1), y2 = getInt(params, "y2", y1), z2 = getInt(params, "z2", z1);
        int minX = Math.min(x1, x2), maxX = Math.max(x1, x2);
        int minY = Math.min(y1, y2), maxY = Math.max(y1, y2);
        int minZ = Math.min(z1, z2), maxZ = Math.max(z1, z2);
        int w = maxX - minX + 1, h = maxY - minY + 1, d = maxZ - minZ + 1;
        if ((long) w * h * d > MAX_READ_VOLUME) {
            throw new IllegalArgumentException("Read volume exceeds cap " + MAX_READ_VOLUME);
        }

        boolean includeLight = getBool(params, "include_light", true);
        boolean includeBiomes = getBool(params, "include_biomes", true);
        boolean includeEntities = getBool(params, "include_entities", true);
        boolean includeHeightmaps = getBool(params, "heightmaps", true);

        ServerChunkCache cache = level.getChunkSource();
        LevelLightEngine light = level.getLightEngine();

        JsonArray palette = new JsonArray();
        palette.add("minecraft:air");
        palette.add("minecraft:structure_void");
        java.util.HashMap<String, Integer> paletteMap = new java.util.HashMap<>();
        paletteMap.put("minecraft:air", 0);
        paletteMap.put("minecraft:structure_void", 1);

        JsonArray cells = new JsonArray();
        JsonArray lightArr = new JsonArray();
        JsonArray biomesArr = new JsonArray();
        JsonArray blockEntitiesArr = new JsonArray();
        JsonObject heightmapsObj = new JsonObject();
        JsonArray hmMotion = new JsonArray();
        JsonArray hmWorld = new JsonArray();
        JsonArray hmOcean = new JsonArray();

        int unloadedColumns = 0;
        BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();

        for (int z = minZ; z <= maxZ; z++) {
            for (int x = minX; x <= maxX; x++) {
                LevelChunk chunk = cache.getChunkNow(x >> 4, z >> 4);
                if (chunk == null) {
                    unloadedColumns++;
                    if (includeHeightmaps) {
                        hmMotion.add(-9999);
                        hmWorld.add(-9999);
                        hmOcean.add(-9999);
                    }
                    continue;
                }
                if (includeHeightmaps) {
                    hmMotion.add(chunk.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, x & 15, z & 15));
                    hmWorld.add(chunk.getHeight(Heightmap.Types.WORLD_SURFACE, x & 15, z & 15));
                    hmOcean.add(chunk.getHeight(Heightmap.Types.OCEAN_FLOOR, x & 15, z & 15));
                }
            }
        }

        for (int y = minY; y <= maxY; y++) {
            for (int z = minZ; z <= maxZ; z++) {
                for (int x = minX; x <= maxX; x++) {
                    LevelChunk chunk = cache.getChunkNow(x >> 4, z >> 4);
                    if (chunk == null) {
                        cells.add(-1);
                        if (includeLight) {
                            lightArr.add(-1);
                            lightArr.add(-1);
                        }
                        if (includeBiomes) {
                            biomesArr.add("unloaded");
                        }
                        continue;
                    }
                    mpos.set(x, y, z);
                    BlockState bs = chunk.getBlockState(mpos);
                    String str = formatBlockState(bs);
                    Integer idx = paletteMap.get(str);
                    if (idx == null) {
                        idx = palette.size();
                        palette.add(str);
                        paletteMap.put(str, idx);
                    }
                    cells.add(idx);

                    if (includeLight) {
                        lightArr.add(light.getLayerListener(LightLayer.BLOCK).getLightValue(mpos));
                        lightArr.add(light.getLayerListener(LightLayer.SKY).getLightValue(mpos));
                    }
                    if (includeBiomes) {
                        Holder<Biome> bh = level.getBiome(mpos);
                        biomesArr.add(bh.unwrapKey().map(k -> k.identifier().toString()).orElse("unknown"));
                    }
                    BlockEntity be = chunk.getBlockEntity(mpos);
                    if (be != null) {
                        JsonObject beo = new JsonObject();
                        beo.addProperty("lx", x - minX);
                        beo.addProperty("ly", y - minY);
                        beo.addProperty("lz", z - minZ);
                        beo.addProperty("id", BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(be.getType()).toString());
                        blockEntitiesArr.add(beo);
                    }
                }
            }
        }

        JsonArray entitiesArr = new JsonArray();
        if (includeEntities) {
            AABB aabb = new AABB(minX, minY, minZ, maxX + 1, maxY + 1, maxZ + 1);
            for (Entity ent : level.getEntities((Entity) null, aabb, e -> true)) {
                JsonObject eo = new JsonObject();
                eo.addProperty("id", BuiltInRegistries.ENTITY_TYPE.getKey(ent.getType()).toString());
                eo.addProperty("x", ent.getX() - minX);
                eo.addProperty("y", ent.getY() - minY);
                eo.addProperty("z", ent.getZ() - minZ);
                eo.addProperty("yaw", ent.getYRot());
                eo.addProperty("pitch", ent.getXRot());
                entitiesArr.add(eo);
            }
        }

        if (includeHeightmaps) {
            heightmapsObj.add("MOTION_BLOCKING_NO_LEAVES", hmMotion);
            heightmapsObj.add("WORLD_SURFACE", hmWorld);
            heightmapsObj.add("OCEAN_FLOOR", hmOcean);
        }

        JsonObject out = new JsonObject();
        out.addProperty("dimension", level.dimension().identifier().toString());
        out.addProperty("origin_x", minX);
        out.addProperty("origin_y", minY);
        out.addProperty("origin_z", minZ);
        out.addProperty("width", w);
        out.addProperty("height", h);
        out.addProperty("depth", d);
        out.addProperty("unloaded_columns", unloadedColumns);
        out.add("palette", palette);
        out.add("cells", cells);
        out.add("block_entities", blockEntitiesArr);
        out.add("entities", entitiesArr);
        if (includeLight) out.add("light", lightArr);
        if (includeBiomes) out.add("biomes", biomesArr);
        if (includeHeightmaps) out.add("heightmaps", heightmapsObj);
        return out;
    }

    private JsonObject handlePlaceBlocks(JsonObject params) {
        ServerLevel level = resolveLevel(getString(params, "dimension", "minecraft:overworld"));
        JsonArray placements = params.getAsJsonArray("blocks");
        if (placements == null) {
            throw new IllegalArgumentException("blocks array is required");
        }
        if (placements.size() > MAX_PLACE_BLOCKS) {
            throw new IllegalArgumentException("Placement count exceeds cap " + MAX_PLACE_BLOCKS);
        }
        int placed = 0;
        for (JsonElement el : placements) {
            JsonObject b = el.getAsJsonObject();
            int x = b.get("x").getAsInt();
            int y = b.get("y").getAsInt();
            int z = b.get("z").getAsInt();
            String stateSpec = b.get("state").getAsString();
            BlockState state = parseBlockState(stateSpec);
            level.setBlock(new BlockPos(x, y, z), state, Block.UPDATE_CLIENTS);
            placed++;
        }
        JsonObject out = new JsonObject();
        out.addProperty("ok", true);
        out.addProperty("placed", placed);
        return out;
    }

    private JsonObject handlePlaceStructure(JsonObject params) {
        String id = getString(params, "structure_id", "");
        int x = getInt(params, "x", 0), y = getInt(params, "y", 64), z = getInt(params, "z", 0);
        ServerLevel level = resolveLevel(getString(params, "dimension", "minecraft:overworld"));
        // Vanilla syntax: /place structure <structure> [<pos>] (no rotation/mirror args)
        String cmd = String.format(Locale.ROOT, "place structure %s %d %d %d", id, x, y, z);
        return execCommand(cmd, null, level);
    }

    private JsonObject handlePlaceJigsaw(JsonObject params) {
        String pool = getString(params, "pool_id", "");
        String target = getString(params, "target", "minecraft:empty");
        int depth = getInt(params, "max_depth", 3);
        int x = getInt(params, "x", 0), y = getInt(params, "y", 64), z = getInt(params, "z", 0);
        ServerLevel level = resolveLevel(getString(params, "dimension", "minecraft:overworld"));
        String cmd = String.format(Locale.ROOT, "place jigsaw %s %s %d %d %d %d", pool, target, depth, x, y, z);
        return execCommand(cmd, null, level);
    }

    private JsonObject handleLocate(JsonObject params) {
        String kind = getString(params, "kind", "biome");
        String targetId = getString(params, "target_id", "");
        ServerLevel level = resolveLevel(getString(params, "dimension", "minecraft:overworld"));
        String cmd = String.format(Locale.ROOT, "locate %s %s", kind, targetId);
        Vec3 originPos = null;
        if (params.has("x") && !params.get("x").isJsonNull() && params.has("z") && !params.get("z").isJsonNull()) {
            int ox = params.get("x").getAsInt();
            int oy = getInt(params, "y", 64);
            int oz = params.get("z").getAsInt();
            originPos = new Vec3(ox, oy, oz);
        }
        JsonObject out = execCommand(cmd, originPos, level);
        if (out.has("ok") && out.get("ok").getAsBoolean()) {
            String output = getString(out, "output", "");
            Matcher m = LOCATE_COORDS_PATTERN.matcher(output);
            if (m.find()) {
                int lx = Integer.parseInt(m.group(1));
                String yRaw = m.group(2);
                int lz = Integer.parseInt(m.group(3));
                JsonArray coords = new JsonArray();
                coords.add(lx);
                if ("~".equals(yRaw)) {
                    coords.add(JsonNull.INSTANCE);
                } else {
                    int ly = Integer.parseInt(yRaw);
                    coords.add(ly);
                    out.addProperty("y", ly);
                }
                coords.add(lz);
                out.add("coordinates", coords);
                out.addProperty("x", lx);
                out.addProperty("z", lz);
            }
            out.addProperty("distance_blocks", getInt(out, "result_code", 0));
        }
        return out;
    }

    private JsonObject handleRunCommand(JsonObject params) {
        String command = getString(params, "command", "");
        if (command.isBlank()) {
            throw new IllegalArgumentException("command is required");
        }
        ServerLevel level = resolveLevel(getString(params, "dimension", "minecraft:overworld"));
        return execCommand(command.startsWith("/") ? command.substring(1) : command, null, level);
    }

    private JsonObject handleRunCommands(JsonObject params) {
        String dim = getString(params, "dimension", "minecraft:overworld");
        int tickSteps = Math.max(0, Math.min(2000, getInt(params, "tick_steps", 0)));
        JsonArray cmds = params.has("commands") && params.get("commands").isJsonArray()
                ? params.getAsJsonArray("commands")
                : new JsonArray();

        JsonObject execResult = onMainThread(() -> {
            ServerLevel level = resolveLevel(dim);
            JsonArray results = new JsonArray();
            boolean allOk = true;
            for (JsonElement el : cmds) {
                String raw = el.getAsString();
                if (raw == null || raw.isBlank()) continue;
                String clean = raw.startsWith("/") ? raw.substring(1) : raw;
                JsonObject res = execCommand(clean, null, level);
                if (!res.get("ok").getAsBoolean()) allOk = false;
                results.add(res);
            }
            JsonObject out = new JsonObject();
            out.addProperty("ok", allOk);
            out.addProperty("dimension", dim);
            out.addProperty("commands_executed", results.size());
            out.add("results", results);
            return out;
        });

        double msptAvg = 0.0;
        double msptMax = 0.0;
        if (tickSteps > 0) {
            TickWaiter waiter = new TickWaiter(tickSteps);
            tickWaiters.add(waiter);
            try {
                List<Long> samples = waiter.future.get(Math.max(30, tickSteps / 5 + 30), TimeUnit.SECONDS);
                long sum = 0L;
                long maxNanos = 0L;
                for (long ns : samples) {
                    sum += ns;
                    if (ns > maxNanos) maxNanos = ns;
                }
                if (!samples.isEmpty()) {
                    msptAvg = (sum / (double) samples.size()) / 1_000_000.0;
                    msptMax = maxNanos / 1_000_000.0;
                }
            } catch (Exception ex) {
                tickWaiters.remove(waiter);
                throw new RuntimeException("Timed out waiting for " + tickSteps + " server ticks: " + ex.getMessage(), ex);
            }
        } else {
            msptAvg = server.getAverageTickTimeNanos() / 1_000_000.0;
            msptMax = msptAvg;
        }
        double tpsAvg = Math.min(20.0, msptAvg > 0.0 ? 1000.0 / msptAvg : 20.0);
        execResult.addProperty("ticks_simulated", tickSteps);
        execResult.addProperty("mspt_avg_ms", Math.round(msptAvg * 1000.0) / 1000.0);
        execResult.addProperty("mspt_max_ms", Math.round(msptMax * 1000.0) / 1000.0);
        execResult.addProperty("tps_avg", Math.round(tpsAvg * 100.0) / 100.0);
        execResult.addProperty("server_avg_mspt_ms", Math.round((server.getAverageTickTimeNanos() / 1_000_000.0) * 1000.0) / 1000.0);
        return execResult;
    }

    private JsonObject handleInspectEntities(JsonObject params) {
        String dim = getString(params, "dimension", "minecraft:overworld");
        ServerLevel level = resolveLevel(dim);
        double cx = 0.0, cy = 64.0, cz = 0.0;
        if (params.has("center") && params.get("center").isJsonArray()) {
            JsonArray c = params.getAsJsonArray("center");
            if (c.size() >= 3) {
                cx = c.get(0).getAsDouble();
                cy = c.get(1).getAsDouble();
                cz = c.get(2).getAsDouble();
            }
        }
        double radius = Math.max(0.5, Math.min(128.0, params.has("radius") && !params.get("radius").isJsonNull() ? params.get("radius").getAsDouble() : 32.0));
        int limit = Math.max(1, Math.min(500, getInt(params, "limit", 200)));
        double r2 = radius * radius;
        final double fcx = cx, fcy = cy, fcz = cz;
        AABB box = new AABB(cx - radius, cy - radius, cz - radius, cx + radius, cy + radius, cz + radius);
        Scoreboard scoreboard = server.getScoreboard();

        JsonArray entitiesArr = new JsonArray();
        for (Entity ent : level.getEntities((Entity) null, box, e -> e.position().distanceToSqr(fcx, fcy, fcz) <= r2)) {
            JsonObject eo = new JsonObject();
            Identifier typeId = BuiltInRegistries.ENTITY_TYPE.getKey(ent.getType());
            eo.addProperty("type", typeId != null ? typeId.toString() : "unknown");
            eo.addProperty("uuid", ent.getStringUUID());
            Vec3 pos = ent.position();
            JsonArray posArr = new JsonArray();
            posArr.add(pos.x);
            posArr.add(pos.y);
            posArr.add(pos.z);
            eo.add("pos", posArr);

            Vec3 mot = ent.getDeltaMovement();
            JsonArray motArr = new JsonArray();
            motArr.add(mot.x);
            motArr.add(mot.y);
            motArr.add(mot.z);
            eo.add("motion", motArr);

            JsonArray rotArr = new JsonArray();
            rotArr.add(ent.getYRot());
            rotArr.add(ent.getXRot());
            eo.add("rotation", rotArr);

            JsonArray tagsArr = new JsonArray();
            for (String tag : ent.entityTags()) {
                tagsArr.add(tag);
            }
            eo.add("tags", tagsArr);

            if (ent instanceof LivingEntity living) {
                eo.addProperty("health", living.getHealth());
                eo.addProperty("max_health", living.getMaxHealth());
                JsonArray effArr = new JsonArray();
                for (MobEffectInstance eff : living.getActiveEffects()) {
                    JsonObject effObj = new JsonObject();
                    effObj.addProperty("id", eff.getEffect().unwrapKey().map(k -> k.identifier().toString()).orElse("unknown"));
                    effObj.addProperty("amplifier", eff.getAmplifier());
                    effObj.addProperty("duration", eff.getDuration());
                    effArr.add(effObj);
                }
                eo.add("active_effects", effArr);
            }

            JsonObject scoresObj = new JsonObject();
            var playerScores = scoreboard.listPlayerScores(ent);
            for (var entry : playerScores.object2IntEntrySet()) {
                Objective obj = entry.getKey();
                scoresObj.addProperty(obj.getName(), entry.getIntValue());
            }
            eo.add("scoreboard", scoresObj);

            if (ent instanceof Merchant merchant) {
                JsonArray offersArr = new JsonArray();
                for (MerchantOffer offer : merchant.getOffers()) {
                    JsonObject oo = new JsonObject();
                    oo.add("cost_a", itemStackToJson(offer.getBaseCostA()));
                    ItemStack costB = offer.getCostB();
                    oo.add("cost_b", costB.isEmpty() ? JsonNull.INSTANCE : itemStackToJson(costB));
                    oo.add("result", itemStackToJson(offer.getResult()));
                    offersArr.add(oo);
                }
                eo.add("offers", offersArr);
            }

            entitiesArr.add(eo);
            if (entitiesArr.size() >= limit) break;
        }

        JsonObject out = new JsonObject();
        out.addProperty("dimension", dim);
        JsonArray centerArr = new JsonArray();
        centerArr.add(cx);
        centerArr.add(cy);
        centerArr.add(cz);
        out.add("center", centerArr);
        out.addProperty("radius", radius);
        out.addProperty("count", entitiesArr.size());
        out.add("entities", entitiesArr);
        return out;
    }

    private static JsonObject itemStackToJson(ItemStack stack) {
        JsonObject o = new JsonObject();
        Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
        o.addProperty("id", id != null ? id.toString() : "unknown");
        o.addProperty("count", stack.getCount());
        return o;
    }

    private JsonObject execCommand(String command) {
        return execCommand(command, null, null);
    }

    private JsonObject execCommand(String command, Vec3 originPos) {
        return execCommand(command, originPos, null);
    }

    private JsonObject execCommand(String command, Vec3 originPos, ServerLevel level) {
        StringBuilder feedback = new StringBuilder();
        boolean[] ok = new boolean[] { false };
        int code = execWithOutput(command, feedback, ok, originPos, level);
        JsonObject out = new JsonObject();
        out.addProperty("command", command);
        out.addProperty("ok", ok[0] || code > 0);
        out.addProperty("result_code", code);
        out.addProperty("output", feedback.toString());
        return out;
    }

    private int execWithOutput(String command, StringBuilder feedback, boolean[] ok, Vec3 originPos, ServerLevel level) {
        final int[] code = new int[] { 0 };
        final boolean[] callbackFired = new boolean[] { false };
        final boolean[] sawFailure = new boolean[] { false };
        CommandSource capture = new CommandSource() {
            @Override
            public void sendSystemMessage(Component component) {
                var color = component.getStyle().getColor();
                if (color != null && color.getValue() == 0xFF5555) {
                    sawFailure[0] = true;
                }
                if (!feedback.isEmpty()) {
                    feedback.append('\n');
                }
                feedback.append(component.getString());
            }

            @Override
            public boolean acceptsSuccess() {
                return true;
            }

            @Override
            public boolean acceptsFailure() {
                return true;
            }

            @Override
            public boolean shouldInformAdmins() {
                return false;
            }
        };
        CommandSourceStack stack = server.createCommandSourceStack()
                .withSource(capture)
                .withCallback((successful, result) -> {
                    callbackFired[0] = true;
                    ok[0] = successful;
                    code[0] = result;
                });
        if (level != null) {
            stack = stack.withLevel(level);
        }
        if (originPos != null) {
            stack = stack.withPosition(originPos);
        }
        try {
            server.getCommands().performPrefixedCommand(stack, "/" + command);
            if (!callbackFired[0] && !sawFailure[0] && !feedback.isEmpty()) {
                ok[0] = true;
            }
            if (sawFailure[0]) {
                ok[0] = false;
            }
            if (feedback.isEmpty()) {
                feedback.append(ok[0] ? "executed" : "command_failed");
            }
        } catch (Exception ex) {
            ok[0] = false;
            if (feedback.isEmpty()) {
                feedback.append(ex.getMessage());
            }
        }
        return code[0];
    }

    private ServerLevel resolveLevel(String dimId) {
        Identifier id = Identifier.parse(dimId);
        ResourceKey<Level> key = ResourceKey.create(Registries.DIMENSION, id);
        ServerLevel level = server.getLevel(key);
        if (level == null) {
            throw new IllegalArgumentException("Unknown dimension: " + dimId);
        }
        return level;
    }

    private static String formatBlockState(BlockState state) {
        Identifier id = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        var props = state.getProperties();
        if (props.isEmpty()) {
            return id.toString();
        }
        StringBuilder sb = new StringBuilder(id.toString()).append('[');
        boolean first = true;
        for (Property<?> prop : props) {
            if (!first) sb.append(',');
            first = false;
            sb.append(prop.getName()).append('=').append(state.getValue(prop).toString().toLowerCase(Locale.ROOT));
        }
        sb.append(']');
        return sb.toString();
    }

    private static BlockState parseBlockState(String spec) {
        String raw = spec.trim();
        String idPart = raw;
        String propPart = "";
        int br = raw.indexOf('[');
        if (br >= 0 && raw.endsWith("]")) {
            idPart = raw.substring(0, br);
            propPart = raw.substring(br + 1, raw.length() - 1);
        }
        Identifier id = Identifier.parse(idPart.contains(":") ? idPart : "minecraft:" + idPart);
        Block block = BuiltInRegistries.BLOCK.getValue(id);
        if (block == Blocks.AIR && !id.toString().equals("minecraft:air")) {
            throw new IllegalArgumentException("Unknown block ID: " + idPart);
        }
        BlockState state = block.defaultBlockState();
        if (!propPart.isEmpty()) {
            for (String item : propPart.split(",")) {
                String[] kv = item.split("=", 2);
                if (kv.length != 2) continue;
                Property<?> prop = block.getStateDefinition().getProperty(kv[0].trim());
                if (prop != null) {
                    state = applyProperty(state, prop, kv[1].trim());
                }
            }
        }
        return state;
    }

    private static <T extends Comparable<T>> BlockState applyProperty(BlockState state, Property<T> prop, String rawVal) {
        Optional<T> parsed = prop.getValue(rawVal);
        return parsed.map(t -> state.setValue(prop, t)).orElse(state);
    }

    private JsonObject onMainThread(Supplier<JsonObject> supplier) {
        CompletableFuture<JsonObject> fut = new CompletableFuture<>();
        server.execute(() -> {
            try {
                fut.complete(supplier.get());
            } catch (Throwable t) {
                fut.completeExceptionally(t);
            }
        });
        try {
            return fut.get(30, TimeUnit.SECONDS);
        } catch (Exception ex) {
            Throwable cause = ex.getCause() != null ? ex.getCause() : ex;
            if (cause instanceof IllegalArgumentException iae) throw iae;
            throw new RuntimeException("Main-thread execution failed: " + cause.getMessage(), cause);
        }
    }

    private static JsonObject diag(String id, String severity, String file, String msg) {
        JsonObject d = new JsonObject();
        d.addProperty("test_id", id);
        d.addProperty("severity", severity);
        d.addProperty("file", file);
        d.addProperty("message", msg == null ? "" : msg);
        return d;
    }

    private static String getString(JsonObject obj, String key, String fallback) {
        return obj.has(key) && !obj.get(key).isJsonNull() ? obj.get(key).getAsString() : fallback;
    }

    private static int getInt(JsonObject obj, String key, int fallback) {
        return obj.has(key) && !obj.get(key).isJsonNull() ? obj.get(key).getAsInt() : fallback;
    }

    private static boolean getBool(JsonObject obj, String key, boolean fallback) {
        return obj.has(key) && !obj.get(key).isJsonNull() ? obj.get(key).getAsBoolean() : fallback;
    }
}
