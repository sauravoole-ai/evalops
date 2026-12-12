"""Verify the installed browser and registered profiles without opening a website."""

import argparse
import asyncio
import os
import sys

from browser_checks import browser_session, load_targets


async def check(runtime_only: bool):
    targets = load_targets(os.getenv("EVALOPS_BROWSER_TARGETS"))
    if not targets and not runtime_only:
        raise ValueError("No supported site profiles are configured.")

    async with asyncio.timeout(12):
        async with browser_session() as browser:
            page = await browser.new_page()
            await page.set_content("<main>Browser ready</main>")
            if await page.locator("main").inner_text() != "Browser ready":
                raise RuntimeError("The browser could not render the local readiness page.")

    return len(targets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-only", action="store_true", help="Allow an empty list of supported sites.")
    options = parser.parse_args()
    try:
        target_count = asyncio.run(check(options.runtime_only))
    except Exception as error:
        print(f"Browser readiness failed: {error}", file=sys.stderr)
        return 1
    print(f"Browser runtime ready. Configured site profiles: {target_count}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
