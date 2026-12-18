// SPDX-License-Identifier: MIT
//
// Verifies a Flight Deck activation edit with EdgeTX's own YAML model loader
// (EdgeTX 2.12.6, Pocket target). Files are read from the simulator SD root
// (radio/src/tests/MODELS/):
//
//   cinema_orig.yml  the model as it was
//   cinema_new.yml   the same model with Telemetry Screen 1 = Script "cinema"
//
// The test passes only if the two load to byte-identical ModelData except for
// screen 1's type and script file. It also writes cinema_gen.yml: a default
// model with that screen set, serialized by EdgeTX, to show the exact YAML.

#include <gtest/gtest.h>
#include <cstring>
#include <vector>

#include "gtests.h"
#include "storage/sdcard_yaml.h"

namespace {

bool loadModel(const char* name, ModelData& out)
{
  memset(&g_model, 0, sizeof(g_model));
  const char* err = readModelYaml(name, (uint8_t*)&g_model, sizeof(g_model));
  if (err) {
    ADD_FAILURE() << name << ": " << err;
    return false;
  }
  memcpy(&out, &g_model, sizeof(ModelData));
  return true;
}

TEST(CinemaActivate, GenerateScreenYaml)
{
  memset(&g_model, 0, sizeof(g_model));
  setModelDefaults();
  g_model.screensType = (g_model.screensType & ~0x03) | TELEMETRY_SCREEN_TYPE_SCRIPT;
  strncpy(g_model.screens[0].script.file, "cinema", LEN_SCRIPT_FILENAME);
  EXPECT_EQ(writeModelYaml("cinema_gen.yml"), nullptr);
}

TEST(CinemaActivate, OnlyScreenOneChanged)
{
  static ModelData before, after;
  if (!loadModel("cinema_orig.yml", before)) return;
  if (!loadModel("cinema_new.yml", after)) return;

  EXPECT_EQ(after.screensType & 0x03, TELEMETRY_SCREEN_TYPE_SCRIPT);
  EXPECT_EQ(std::string(after.screens[0].script.file,
                        strnlen(after.screens[0].script.file, LEN_SCRIPT_FILENAME)),
            "cinema");

  // Everything else must be identical.
  ModelData expected;
  memcpy(&expected, &before, sizeof(ModelData));
  expected.screensType = (before.screensType & ~0x03) | (after.screensType & 0x03);
  memcpy(&expected.screens[0], &after.screens[0], sizeof(after.screens[0]));
  size_t diffs = 0, first = SIZE_MAX;
  auto* a = reinterpret_cast<const uint8_t*>(&expected);
  auto* b = reinterpret_cast<const uint8_t*>(&after);
  for (size_t i = 0; i < sizeof(ModelData); i++)
    if (a[i] != b[i]) { diffs++; if (first == SIZE_MAX) first = i; }
  EXPECT_EQ(diffs, 0u) << "first differing byte offset " << first;
  printf("[activate] ModelData %zu bytes compared, %zu differ outside screen 1\n",
         sizeof(ModelData), diffs);
  printf("[activate] model name '%.*s', mixes/LS/SF identical: %s\n", LEN_MODEL_NAME,
         after.header.name, diffs == 0 ? "yes" : "NO");
}

}  // namespace
