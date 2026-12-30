import { expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { URL } from "node:url";

import worker from "./index";

it("keeps the API on demand with no scheduled handler or cron", () => {
  const config = JSON.parse(readFileSync(new URL("../wrangler.jsonc", import.meta.url), "utf8"));
  expect(config.triggers.crons).toEqual([]);
  expect(worker).not.toHaveProperty("scheduled");
});
