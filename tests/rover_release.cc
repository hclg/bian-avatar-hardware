#include "release_policy.h"
#include <cassert>
int main() {
    const std::string base = "https://bian.hclogo.cn/bian/firmware/";
    assert(bian::release_route("5.0.8", base+"5.0.8.bin"));
    for (auto v : {"5.1", "5.0.01", "5.0.8/..", "4.0.1", "5.100000.1", "5.1.-2"})
        assert(!bian::release_version(v));
    assert(!bian::release_route("5.0.8", base+"5.0.7.bin"));
    assert(!bian::release_route("5.0.8", base+"5.0.8.bin?x"));
    assert(!bian::release_route("5.0.8", "https://other.invalid/5.0.8.bin"));
}
