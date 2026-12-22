(() => {
  "use strict";
  const SPECS = Object.freeze({
    "omp": Object.freeze({ kind: "host-cli", action: "COPY INSTALL" }),
    "godspeed-directive": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "tower-mode": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "minerva-app": Object.freeze({ kind: "repo", action: "DOWNLOAD APK" }),
    "search-apk": Object.freeze({ kind: "repo", action: "DOWNLOAD APK" }),
    "allience-frontier-transcription": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "allience-frontier-free-tts": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "allience-frontier-dlp": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "allience-frontier-vault": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "the-netsshark": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "eurekabutwwkd": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "omarchy-postits": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
  });
  const AUTHORITIES = Object.freeze({
    "omp": Object.freeze({
      provenance: "https://github.com/can1357/oh-my-pi",
      bootstrap: "upstream-installer",
      localCommand: "omp",
      c: "curl -fsSL https://omp.sh/install | sh",
    }),
    "godspeed-directive": Object.freeze({
      provenance: "https://github.com/VeigaPunk/godspeed-directive",
      bootstrap: "git-clone-installer",
      localCommand: "/skill:godspeed",
      c: 'd=$(mktemp -d "${TMPDIR:-/tmp}/godspeed.XXXXXX") && git clone -q --depth 1 https://github.com/VeigaPunk/godspeed-directive "$d" && sh "$d/install.sh" omp',
    }),
    "tower-mode": Object.freeze({
      provenance: "https://github.com/VeigaPunk/tower-mode",
      bootstrap: "git-clone-installer",
      localCommand: "/skill:tower <goal>",
      c: 'd=$(mktemp -d "${TMPDIR:-/tmp}/tower.XXXXXX") && git clone -q --depth 1 https://github.com/VeigaPunk/tower-mode "$d" && sh "$d/install.sh" omp',
    }),
    "minerva-app": Object.freeze({
      provenance: "https://github.com/VeigaPunk/minerva-app",
      bootstrap: "release-apk",
      localCommand: "adb install minerva.apk",
      c: "https://github.com/VeigaPunk/minerva-app/releases/latest/download/minerva.apk",
    }),
    "search-apk": Object.freeze({
      provenance: "https://github.com/VeigaPunk/search-apk",
      bootstrap: "release-apk",
      localCommand: "adb install search-apk.apk",
      c: "https://github.com/VeigaPunk/search-apk/releases/latest/download/search-apk.apk",
    }),
    "allience-frontier-transcription": Object.freeze({
      provenance: "https://github.com/VeigaPunk/allience-frontier-transcription",
      bootstrap: "git-clone-installer",
      localCommand: "aft toggle",
      c: "git clone https://github.com/VeigaPunk/allience-frontier-transcription.git && cd allience-frontier-transcription && ./install.sh",
    }),
    "allience-frontier-free-tts": Object.freeze({
      provenance: "https://github.com/VeigaPunk/allience-frontier-free-tts",
      bootstrap: "git-clone-installer",
      localCommand: "./scripts/chunk-text.sh",
      c: "git clone https://github.com/VeigaPunk/allience-frontier-free-tts.git && cd allience-frontier-free-tts && ./scripts/chunk-text.sh -h",
    }),
    "allience-frontier-dlp": Object.freeze({
      provenance: "https://github.com/VeigaPunk/allience-frontier-dlp",
      bootstrap: "git-clone-installer",
      localCommand: "afd toggle",
      c: "git clone https://github.com/VeigaPunk/allience-frontier-dlp.git && cd allience-frontier-dlp && ./install.sh",
    }),
    "allience-frontier-vault": Object.freeze({
      provenance: "https://github.com/VeigaPunk/ds4cc-marketplace/tree/main/allience-frontier-vault",
      bootstrap: "git-clone-installer",
      localCommand: "afv login",
      c: "git clone --depth 1 https://github.com/VeigaPunk/ds4cc-marketplace.git && cd ds4cc-marketplace/allience-frontier-vault && ./install.sh",
    }),
    "the-netsshark": Object.freeze({
      provenance: "https://github.com/VeigaPunk/netsshark",
      bootstrap: "git-clone-installer",
      localCommand: 'codex "Use the-netsshark skill"',
      c: "git clone https://github.com/VeigaPunk/netsshark.git && cd netsshark",
    }),
    "eurekabutwwkd": Object.freeze({
      provenance: "https://github.com/VeigaPunk/eurekabutwwkd",
      bootstrap: "git-clone-installer",
      localCommand: "/skill:eurekabutwwkd",
      c: 'git clone --depth 1 https://github.com/VeigaPunk/eurekabutwwkd.git "$HOME/.agents/skills/eurekabutwwkd"',
    }),
    "omarchy-postits": Object.freeze({
      provenance: "https://github.com/VeigaPunk/omarchy-postits",
      bootstrap: "git-clone-installer",
      localCommand: "gkeep",
      c: "git clone https://github.com/VeigaPunk/omarchy-postits.git ~/.local/share/omarchy-postits && ~/.local/share/omarchy-postits/install.sh",
    }),
  });
  globalThis.DS4CC_RINNEGAN_ADMIT = (record) => {
    if (!record || typeof record !== "object") return false;
    const spec = SPECS[record.n];
    if (!spec || record.kind !== spec.kind || record.action !== spec.action) return false;
    if (record.admitted !== true || record.rinnegan !== true || record.shipped !== true) return false;
    if (typeof record.c !== "string" || record.c.length === 0) return false;
    const authority = AUTHORITIES[record.n];
    return !!authority
      && record.provenance === authority.provenance
      && record.bootstrap === authority.bootstrap
      && record.localCommand === authority.localCommand
      && record.c === authority.c;
  };
})();
