(() => {
  const REPO = "zhx-ic/goga-pet";
  const petImg = document.getElementById("pet-img");
  const petStage = document.getElementById("pet-stage");
  const statePill = document.getElementById("state-pill");
  const bubbleLayer = document.getElementById("bubble-layer");
  const skinTabs = document.querySelectorAll(".skin-tab");
  const ctrlBtns = document.querySelectorAll(".ctrl-btn");

  let assetBase = "./assets";
  let currentSkin = "piggy";
  let currentState = "idle";
  let revertTimer = null;
  let lastMouseMove = 0;

  const STATE_LABELS = {
    idle: "发呆中",
    typing: "疯狂打字中 ⌨️",
    mouse: "滑动鼠标中 🖱️",
    slam: "拍桌庆祝中 💥",
    offwork: "下班庆祝中 🎉",
  };

  const BUBBLE_THEMES = [
    { bg: "#fff5f8", border: "#f2bace", color: "#a83060" },
    { bg: "#f0f8ff", border: "#b0d4f6", color: "#2462a8" },
    { bg: "#fffcf2", border: "#f0d8a8", color: "#8a5c20" },
  ];

  function getAssetUrl(skin, state) {
    if (state === "offwork") {
      return `${assetBase}/offwork.webp`;
    }
    return `${assetBase}/skins/${skin}/${state}.webp`;
  }

  // Fallback to ../assets when previewing docs/index.html directly from local disk
  petImg.addEventListener("error", () => {
    if (assetBase === "./assets") {
      assetBase = "../assets";
      petImg.src = getAssetUrl(currentSkin, currentState);
    }
  });

  function setState(state, holdMs = 0) {
    clearTimeout(revertTimer);
    if (currentState !== state) {
      currentState = state;
      petImg.src = getAssetUrl(currentSkin, state);
    }
    statePill.textContent = STATE_LABELS[state] || state;

    if (holdMs > 0) {
      revertTimer = setTimeout(() => {
        setState("idle", 0);
      }, holdMs);
    }
  }

  function spawnKeyBubble(label) {
    const el = document.createElement("span");
    el.className = "key-bubble";
    const theme = BUBBLE_THEMES[Math.floor(Math.random() * BUBBLE_THEMES.length)];
    el.textContent = label;
    el.style.background = theme.bg;
    el.style.borderColor = theme.border;
    el.style.color = theme.color;
    el.style.left = `${22 + Math.random() * 56}%`;
    el.style.top = `${52 + Math.random() * 16}%`;
    el.style.setProperty("--rot", `${(Math.random() * 16 - 8).toFixed(1)}deg`);
    bubbleLayer.appendChild(el);
    setTimeout(() => el.remove(), 860);
  }

  skinTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const skin = tab.dataset.skin;
      if (!skin || skin === currentSkin) return;
      currentSkin = skin;
      skinTabs.forEach((t) => t.classList.toggle("active", t === tab));
      petImg.src = getAssetUrl(currentSkin, currentState);
    });
  });

  ctrlBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const action = btn.dataset.action;
      if (action === "typing") {
        const sampleKeys = ["G", "O", "G", "A", "Space", "Ctrl+S"];
        spawnKeyBubble(sampleKeys[Math.floor(Math.random() * sampleKeys.length)]);
        setState("typing", 1600);
      } else if (action === "mouse") {
        setState("mouse", 1600);
      } else if (action === "slam") {
        spawnKeyBubble("↵ Enter");
        setState("slam", 1500);
      } else if (action === "offwork") {
        setState("offwork", 3200);
      }
    });
  });

  window.addEventListener("keydown", (e) => {
    if (e.target && ["INPUT", "TEXTAREA"].includes(e.target.tagName)) return;
    if (e.key === "Enter") {
      spawnKeyBubble("↵ Enter");
      setState("slam", 1450);
    } else if (e.key.length === 1 || ["Backspace", "Tab", "Escape", "Delete"].includes(e.key)) {
      const label = e.key === " " ? "Space" : e.key.length === 1 ? e.key.toUpperCase() : e.key;
      spawnKeyBubble(label);
      if (currentState !== "slam") {
        setState("typing", 900);
      }
    }
  });

  petStage.addEventListener("mousemove", () => {
    const now = Date.now();
    if (now - lastMouseMove < 120) return;
    lastMouseMove = now;
    if (currentState === "idle" || currentState === "mouse") {
      setState("mouse", 850);
    }
  });

  // Fetch latest release metadata from GitHub API
  function formatBytes(bytes) {
    if (!bytes) return "";
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  fetch(`https://api.github.com/repos/${REPO}/releases/latest`)
    .then((res) => (res.ok ? res.json() : null))
    .then((rel) => {
      if (!rel || !rel.tag_name) return;
      const versionBadge = document.getElementById("version-badge");
      const releaseVersion = document.getElementById("release-version");
      if (versionBadge) versionBadge.textContent = rel.tag_name;
      if (releaseVersion) releaseVersion.textContent = rel.tag_name;

      const assets = Array.isArray(rel.assets) ? rel.assets : [];
      const setup = assets.find((a) => a.name.endsWith("Setup.exe"));
      const portable = assets.find((a) => a.name.endsWith("Portable.zip"));

      if (setup) {
        const meta = document.getElementById("setup-meta");
        if (meta) meta.textContent = `Setup.exe · ${formatBytes(setup.size)}`;
        document.getElementById("btn-setup").href = setup.browser_download_url;
        document.getElementById("card-setup").href = setup.browser_download_url;
      }
      if (portable) {
        const meta = document.getElementById("portable-meta");
        if (meta) meta.textContent = `Portable.zip · ${formatBytes(portable.size)}`;
        document.getElementById("btn-portable").href = portable.browser_download_url;
        document.getElementById("card-portable").href = portable.browser_download_url;
      }
    })
    .catch(() => {
      // Keep default latest/download links if API is unreachable
    });
})();
