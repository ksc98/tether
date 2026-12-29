#pragma once

#include <nlohmann/json.hpp>
#include <string>

namespace tether {
    // Local-only developer clipboard bridge. All calls run on the daemon event loop.
    void devlink_request(int fd, const nlohmann::json& request);
    void devlink_closed(int fd);
    void devlink_recheck();
    void devlink_copy(const std::string& data, bool image);
    std::string devlink_transport();
} // namespace tether
