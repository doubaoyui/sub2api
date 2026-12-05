"""Fetch pinned public artifacts, without importing or executing their content."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent / 'public-evidence'
SOURCES = {
    'ios-anvil-18-2-diff.md': 'https://raw.githubusercontent.com/blacktop/ipsw-diffs/f2051b9dfd7c5dd8f5112e6a86f5e054bf6db99a/iOS/18_2_22C5109p__vs_18_2_22C5125e/DYLIBS/Anvil.md',
    'macos-anvil-diff.md': 'https://raw.githubusercontent.com/blacktop/ipsw-diffs/f2051b9dfd7c5dd8f5112e6a86f5e054bf6db99a/macOS/15_3_2_24D81__vs_15_4_24E248/DYLIBS/Anvil.md',
    'ios-anvil-xcode-diff.md': 'https://raw.githubusercontent.com/blacktop/ipsw-diffs/f2051b9dfd7c5dd8f5112e6a86f5e054bf6db99a/iOS/18_5_22F76__vs_26_0_23A5260n/DYLIBS/Anvil.md',
    'macos-settings-diff.md': 'https://raw.githubusercontent.com/blacktop/ipsw-diffs/f2051b9dfd7c5dd8f5112e6a86f5e054bf6db99a/macOS/15_3_2_24D81__vs_15_4_24E248/DYLIBS/GenerativeAssistantSettings.md',
    'ios-partner-service-diff.md': 'https://raw.githubusercontent.com/blacktop/ipsw-diffs/f2051b9dfd7c5dd8f5112e6a86f5e054bf6db99a/iOS/26_0_23A5276f__vs_26_0_23A5287g/DYLIBS/GenerativePartnerServiceUI.md',
    'macos-partner-service-headers.h': 'https://raw.githubusercontent.com/thatmarcel/macOS-26.4-headers/4d5d4f5eba9020ff6bf2879071d565dcce0f4db1/headers/GenerativePartnerServiceUI/GenerativePartnerServiceUI.h',
    'macos-external-auth-helper.h': 'https://raw.githubusercontent.com/thatmarcel/macOS-26.4-headers/4d5d4f5eba9020ff6bf2879071d565dcce0f4db1/headers/GenerativePartnerServiceUI/_TtC26GenerativePartnerServiceUI29ExternalAIAuthenticatorHelper.h',
}

def fetch(item):
    name, url = item
    target = ROOT / name
    cached = target.exists()
    if cached:
        content = target.read_bytes()
    else:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({'https': 'http://127.0.0.1:7897'}))
        with opener.open(url, timeout=30) as response:
            content = response.read(4 * 1024 * 1024 + 1)
        if len(content) > 4 * 1024 * 1024:
            raise ValueError('Size limit exceeded')
        target.write_bytes(content)
    return {'file': name, 'source': url, 'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(), 'cached': cached}

if __name__ == '__main__':
    ROOT.mkdir(exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(fetch, SOURCES.items()))
    (ROOT / 'manifest-focused-sources.json').write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(results, indent=2))
