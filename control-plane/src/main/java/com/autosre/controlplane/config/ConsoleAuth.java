package com.autosre.controlplane.config;

import com.autosre.controlplane.controller.ConsoleController;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.HandlerInterceptor;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

@Configuration
public class ConsoleAuth implements WebMvcConfigurer {
    private final String reader;
    public ConsoleAuth(@Value("${CONSOLE_KEY:}") String reader) {
        this.reader = reader;
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(new HandlerInterceptor() {
            @Override
            public boolean preHandle(HttpServletRequest req, HttpServletResponse res, Object handler) {
                if (!(handler instanceof HandlerMethod method)
                        || !ConsoleController.class.isAssignableFrom(method.getBeanType())) return true;
                res.setHeader("Cache-Control", "no-store");
                var value = req.getHeader("X-Key");
                if (!reader.isBlank() && value != null && MessageDigest.isEqual(
                        reader.getBytes(StandardCharsets.UTF_8), value.getBytes(StandardCharsets.UTF_8))) return true;
                res.setStatus(401);
                return false;
            }
        });
    }
}
