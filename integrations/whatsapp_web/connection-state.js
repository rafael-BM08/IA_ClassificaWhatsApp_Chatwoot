export function createConnectionGuard() {
  let starting = false;
  return {
    begin() {
      if (starting) return false;
      starting = true;
      return true;
    },
    end() {
      starting = false;
    },
  };
}

export function resolveLiveWhatsAppVersion(result) {
  const version = result?.version;
  if (
    result?.isLatest !== true ||
    !Array.isArray(version) ||
    version.length !== 3 ||
    version.some(part => !Number.isInteger(part) || part < 1)
  ) return null;
  return version;
}

export function shouldResumeSavedSession(sessionFiles) {
  return sessionFiles.includes("creds.json");
}

export function createQrPublisher(encode, publish, fail) {
  let generation = 0;
  return {
    clear() {
      generation++;
    },
    async render(payload) {
      const current = ++generation;
      try {
        const dataUrl = await encode(payload, {
          errorCorrectionLevel: "M",
          margin: 2,
          width: 320,
        });
        if (current === generation) publish(dataUrl);
      } catch {
        if (current === generation) fail();
      }
    },
  };
}
