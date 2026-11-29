(() => {
  "use strict";
  const SPECS = Object.freeze({
    "omp": Object.freeze({ kind: "host-cli", action: "COPY INSTALL" }),
    "godspeed-directive": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "tower-mode": Object.freeze({ kind: "repo", action: "COPY INSTALL" }),
    "minerva-app": Object.freeze({ kind: "repo", action: "DOWNLOAD APK" }),
    "search-apk": Object.freeze({ kind: "repo", action: "DOWNLOAD APK" }),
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
