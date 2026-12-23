package com.autosre.controlplane.service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.springframework.stereotype.Service;

@Service
public class DeduplicationService {

    private static final Pattern MEMORY_ADDRESS_PATTERN = Pattern.compile("0x[0-9a-fA-F]+");
    private static final Pattern UUID_PATTERN = Pattern.compile(
            "\\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\\b");
    private static final Pattern ISO_TIMESTAMP_PATTERN = Pattern.compile(
            "\\d{4}-\\d{2}-\\d{2}[T ]\\d{2}:\\d{2}:\\d{2}(?:\\.\\d+)?(?:Z|[+-]\\d{2}:?\\d{2})?");
    private static final Pattern TIME_ONLY_PATTERN = Pattern.compile("\\b\\d{2}:\\d{2}:\\d{2}(?:\\.\\d+)?\\b");
    private static final Pattern PYTHON_FRAME_PATTERN = Pattern.compile(
            "File \"([^\"]+)\", line (\\d+), in ([^\\s]+)");
    private static final Pattern LINE_OFFSET_PATTERN = Pattern.compile(",\\s*line\\s+\\d+");
    private static final Pattern WHITESPACE_PATTERN = Pattern.compile("\\s+");

    public String computeHash(String repoUrl, String exceptionType, String rawStackTrace) {
        return computeHash(repoUrl, exceptionType, rawStackTrace, "main");
    }

    public String computeHash(String repoUrl, String exceptionType, String rawStackTrace, String branch) {
        // Preserve existing main-branch keys. Git branch names are case sensitive.
        String normalizedRepo = normalizeToken(repoUrl);
        if (!"main".equals(branch)) normalizedRepo += "\nbranch=" + branch;
        String normalizedException = normalizeToken(exceptionType);
        List<String> topFrames = extractNormalizedTopFrames(rawStackTrace, 3);
        String canonical = normalizedRepo + "|" + normalizedException + "|" + String.join("||", topFrames);
        return sha256Hex(canonical);
    }

    public List<String> extractNormalizedTopFrames(String rawStackTrace, int limit) {
        if (rawStackTrace == null || rawStackTrace.isBlank()) {
            return List.of();
        }

        List<String> repoFrames = new ArrayList<>();
        List<String> allFrames = new ArrayList<>();

        String[] lines = rawStackTrace.split("\\r?\\n");
        for (String line : lines) {
            String trimmed = line.trim();
            if (trimmed.isEmpty()) {
                continue;
            }
            Matcher pyMatcher = PYTHON_FRAME_PATTERN.matcher(trimmed);
            if (pyMatcher.find()) {
                String filePath = pyMatcher.group(1);
                String lineNum = pyMatcher.group(2);
                String funcName = pyMatcher.group(3);
                boolean externalFrame = isExternalFrame(filePath);
                String normalizedPath = normalizeFilePath(filePath);
                String frame = externalFrame
                        ? "File \"" + normalizedPath + "\", in " + funcName
                        : "File \"" + normalizedPath + "\", line " + lineNum + ", in " + funcName;
                frame = stripDynamicNoise(frame);
                allFrames.add(frame);
                if (!externalFrame) {
                    repoFrames.add(frame);
                }
            } else if (trimmed.startsWith("at ")) {
                String frame = stripDynamicNoise(trimmed);
                if (isExternalFrame(frame)) {
                    frame = frame.replaceAll(":\\d+\\)", ")");
                } else {
                    repoFrames.add(frame);
                }
                allFrames.add(frame);
            }
        }

        List<String> chosen;
        if (!repoFrames.isEmpty()) {
            // In Python tracebacks, the deepest (last) frames are closest to the crash site.
            chosen = takeLastReversed(repoFrames, limit);
        } else if (!allFrames.isEmpty()) {
            chosen = takeLastReversed(allFrames, limit);
        } else {
            // Fallback for unstructured single-line or custom traces.
            List<String> fallback = new ArrayList<>();
            for (String line : lines) {
                String cleaned = stripDynamicNoise(line.trim());
                if (cleaned.isEmpty() || cleaned.startsWith("Traceback")) {
                    continue;
                }
                cleaned = LINE_OFFSET_PATTERN.matcher(cleaned).replaceAll("");
                fallback.add(cleaned);
                if (fallback.size() >= limit) {
                    break;
                }
            }
            chosen = fallback;
        }
        return chosen;
    }

    public String stripDynamicNoise(String input) {
        if (input == null) {
            return "";
        }
        String sanitized = MEMORY_ADDRESS_PATTERN.matcher(input).replaceAll("0xADDR");
        sanitized = ISO_TIMESTAMP_PATTERN.matcher(sanitized).replaceAll("<TS>");
        sanitized = UUID_PATTERN.matcher(sanitized).replaceAll("<UUID>");
        sanitized = TIME_ONLY_PATTERN.matcher(sanitized).replaceAll("<TIME>");
        sanitized = WHITESPACE_PATTERN.matcher(sanitized).replaceAll(" ").trim();
        return sanitized;
    }

    private List<String> takeLastReversed(List<String> frames, int limit) {
        List<String> result = new ArrayList<>(Math.min(limit, frames.size()));
        for (int i = frames.size() - 1; i >= 0 && result.size() < limit; i--) {
            result.add(frames.get(i));
        }
        return result;
    }

    private boolean isExternalFrame(String path) {
        String lower = path.replace('\\', '/').toLowerCase();
        return lower.contains("/site-packages/")
                || lower.contains("/dist-packages/")
                || lower.contains("/usr/lib/python")
                || lower.contains("/usr/local/lib/python")
                || lower.contains("/lib/python")
                || lower.contains("<frozen")
                || lower.startsWith("java.")
                || lower.startsWith("jdk.")
                || lower.startsWith("sun.")
                || lower.contains("org.springframework.");
    }

    private String normalizeFilePath(String path) {
        return path.replace('\\', '/').trim();
    }

    private String normalizeToken(String token) {
        return token == null ? "" : token.trim().toLowerCase();
    }

    private String sha256Hex(String input) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] hash = digest.digest(input.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(hash);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 algorithm not available", e);
        }
    }
}
