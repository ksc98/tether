#include "tether/devlink.hpp"
#include "net_internal.hpp"
#include "tether/net.hpp"
#include "tether/net_trust.hpp"
#include "tether/wayland.hpp"

#include <arpa/inet.h>
#include <sys/socket.h>

namespace tether {
    namespace {
        // Exactly one device. Keep transfer state only for the lifetime of its Unix socket.
        struct Bridge {
            int fd = -1;
            std::string transport;
            sockaddr_storage local{};
            uint64_t revision = 0;
            ClipboardImageReceiver image;

            bool allowed() const {
                if (!clipboard_auto_share() || !g_wayland || !g_wayland->clipboard_available())
                    return false;
                if (transport == "USB")
                    return true;
                return transport == "Wi-Fi" && !lan_off() &&
                       lan_local_addr_trusted(reinterpret_cast<const sockaddr*>(&local));
            }
        } bridge;

        bool parse_address(const std::string& address, sockaddr_storage& local) {
            auto* v4 = reinterpret_cast<sockaddr_in*>(&local);
            auto* v6 = reinterpret_cast<sockaddr_in6*>(&local);
            if (inet_pton(AF_INET, address.c_str(), &v4->sin_addr) == 1)
                local.ss_family = AF_INET;
            else if (inet_pton(AF_INET6, address.c_str(), &v6->sin6_addr) == 1)
                local.ss_family = AF_INET6;
            else
                return false;
            return true;
        }
    } // namespace

    std::string devlink_transport() { return bridge.transport; }

    void devlink_closed(int fd) {
        if (bridge.fd == fd)
            bridge = {};
    }

    void devlink_recheck() {
        if (bridge.fd >= 0 && !bridge.allowed()) {
            shutdown(bridge.fd, SHUT_RDWR);
            bridge = {};
        }
    }

    void devlink_request(int fd, const nlohmann::json& request) {
        const auto reply = [&](bool ok) {
            write_plain_packet(fd, nlohmann::json{{"command", "devlink"}, {"ok", ok}}.dump() + "\n");
        };
        const auto action = request.value("action", "");
        if (action == "open" || action == "check") {
            Bridge next;
            next.fd = fd;
            next.transport = request.value("transport", "");
            if (bridge.fd >= 0 ||
                (next.transport == "Wi-Fi" && !parse_address(request.value("local", ""), next.local)) ||
                !next.allowed())
                return reply(false);
            if (action == "check")
                return reply(true);
            // The bridge gets local selection events only, never broadcasts relayed from other devices.
            unregister_client_fd(fd);
            bridge = std::move(next);
            return reply(true);
        }

        if (fd != bridge.fd || !bridge.allowed())
            return reply(false);
        // The desktop may have changed while the phone was reading a large selection.
        if (action == "start") {
            bridge.image.start("phone", request.at("size").get<size_t>());
            return;
        }
        if (action == "chunk") {
            bridge.image.chunk("phone", request.at("data").get_ref<const std::string&>());
            return;
        }
        if (!request.contains("revision") || request.at("revision") != bridge.revision)
            return reply(false);
        if (action == "text") {
            const auto& text = request.at("content").get_ref<const std::string&>();
            if (text.empty())
                return reply(false);
            g_wayland->copy_to_clipboard(text);
        } else if (action == "finish") {
            const auto png = bridge.image.finish("phone");
            if (png.empty())
                return reply(false);
            g_wayland->copy_image_to_clipboard(png);
        } else {
            return reply(false);
        }
        reply(true);
    }

    void devlink_copy(const std::string& data, bool image) {
        devlink_recheck();
        if (bridge.fd < 0)
            return;
        // A missed frame makes the session unsafe to resume. Drop it so the
        // service reconnects with a clean baseline instead of applying stale data.
        const auto send = [](const std::string& line) {
            if (line.size() >= MAX_CLIENT_BUFFER_BYTES || !write_plain_packet(bridge.fd, line + "\n")) {
                shutdown(bridge.fd, SHUT_RDWR);
                bridge = {};
                return false;
            }
            return true;
        };
        ++bridge.revision;
        if (image) {
            auto parts = clipboard_image_messages(data, "updated");
            if (parts.empty()) {
                send(nlohmann::json{{"command", "skip"}, {"revision", bridge.revision}}.dump());
                return;
            }
            auto start = nlohmann::json::parse(parts.front());
            start["revision"] = bridge.revision;
            parts.front() = start.dump();
            for (const auto& line : parts)
                if (!send(line))
                    return;
        } else {
            send(nlohmann::json{{"command", "text"}, {"content", data}, {"revision", bridge.revision}}.dump(
                -1, ' ', false, nlohmann::json::error_handler_t::replace));
        }
    }
} // namespace tether
