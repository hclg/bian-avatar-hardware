#pragma once
#include <string>
#include <string_view>

namespace bian {
// Canonical V5 semver only. No query, path, alternate host or arbitrary URLs.
inline bool release_version(std::string_view v) {
    if (v.substr(0, 2) != "5.") return false;
    v.remove_prefix(2);
    auto dot = v.find('.');
    if (dot == v.npos) return false;
    for (auto part : {v.substr(0, dot), v.substr(dot + 1)}) {
        if (part.empty() || part.size() > 5 || (part.size() > 1 && part[0] == '0') ||
            part.find_first_not_of("0123456789") != part.npos) return false;
    }
    return true;
}
inline bool release_route(const std::string& v, const std::string& url) {
    return release_version(v) && url == "https://bian.hclogo.cn/bian/firmware/" + v + ".bin";
}
}  // namespace bian
