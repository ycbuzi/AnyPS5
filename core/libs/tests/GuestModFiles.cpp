#include "prx/libc/include/General.hpp"
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <string>

// Loose-file mods (ANYPS5_MODS_FILES): a file in the mods folder replaces /app0's file at the same path,
// ASCII case aside; other files, directories and modules still resolve to the title's own.

extern "C" {
int APS5_VABI access_nid_postfix(const char*, int);
}

static void Require(bool value) { if (!value) std::abort(); }

static void Write(const std::filesystem::path& path, const char* text) {
    std::filesystem::create_directories(path.parent_path());
    std::ofstream output(path, std::ios::binary);
    output << text;
}

static std::string Read(const std::filesystem::path& path) {
    std::ifstream input(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>()};
}

static bool Same(const std::filesystem::path& left, const std::filesystem::path& right) {
    std::error_code error;
    return std::filesystem::equivalent(left, right, error) && !error;
}

int main() {
    const auto name = "anyps5-mod-files-test-" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count());
    const auto base = std::filesystem::current_path() / name;
    const auto game = base / "game";
    const auto mods = base / "mods";
    Write(game / "data.rpf", "title");
    Write(game / "sub" / "Tex.ttpf", "title");
    Write(game / "keep.txt", "title");
    Write(mods / "DATA.rpf", "mod");
    Write(mods / "sub" / "tex.ttpf", "mod");
    Write(mods / "eboot.bin", "mod");
    Write(game / "eboot.bin", "title");

    // Read once, at the first path resolved: set before anything resolves.
#ifdef _WIN32
    Require(_putenv_s("ANYPS5_MODS_FILES", mods.string().c_str()) == 0);
#else
    Require(setenv("ANYPS5_MODS_FILES", mods.string().c_str(), 1) == 0);
#endif
    AddPathAlias_nid_no_patch("app0", game.string().c_str());

    Require(Same(ResolvePath_nid_no_patch("/app0/data.rpf"), mods / "DATA.rpf"));
    Require(Read(ResolvePath_nid_no_patch("/APP0/Data.RPF")) == "mod");
    Require(Same(ResolvePath_nid_no_patch("/app0/sub/./Tex.ttpf"), mods / "sub" / "tex.ttpf"));
    Require(Same(ResolvePath_nid_no_patch("/app0/keep.txt"), game / "keep.txt"));
    Require(Same(ResolvePath_nid_no_patch("/app0/sub/"), game / "sub"));
    Require(access_nid_postfix("/app0/sub/tex.ttpf", 4) == 0);
    // Modules are relinked from the title's own files and are never replaced.
    Require(Same(ResolvePathOrRelinkedModule_nid_no_patch("/app0/eboot.bin"), game / "eboot.bin"));
    // Only /app0 is modded.
    Require(!Same(ResolvePath_nid_no_patch("/data.rpf"), mods / "DATA.rpf"));

    RemovePathAlias_nid_no_patch("app0");
    std::error_code error;
    std::filesystem::remove_all(base, error);
    return 0;
}
