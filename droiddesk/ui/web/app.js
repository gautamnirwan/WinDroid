const state = {
  env: null,
  avds: [],
  devices: [],
  webcams: [],
  apps: [],
  selectedApks: [],
  maximized: false,
  logOffset: 0,
  keymaps: [],
  activeKeymap: null,
  kmArmed: false,
  kmPlaceMode: null, // null | "tap" | "wasd" | "aim"
  kmPendingClick: null, // { nx, ny } waiting for keypress
};

function api() {
  return window.pywebview.api;
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 3400);
}

function switchTab(tabName) {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabName}`);
  });
}

async function refreshAll(isInitial = false) {
  const sdkInput = document.getElementById("sdk-path-input");
  const customSdk = sdkInput.value.trim() || null;
  try {
    const data = await api().get_state(customSdk);
    state.env = data.env;
    state.avds = data.avds;
    state.devices = data.devices;
    state.webcams = data.webcams || [];

    if (data.env.sdk_root) {
      sdkInput.value = data.env.sdk_root;
    }

    renderStatus();
    renderWebcams();
    renderAvds();
    renderDeviceSelect();
    renderSetupChecklist();

    if (isInitial && !data.env.is_ready_to_run && data.avds.length === 0) {
      switchTab("setup");
    }

    if (getActiveSerial()) {
      await refreshApps();
    } else {
      state.apps = [];
      renderApps();
    }
  } catch (err) {
    showToast(`Refresh failed: ${err}`);
  }
}

function getActiveSerial() {
  return document.getElementById("active-device-select").value || "";
}

function renderStatus() {
  const env = state.env;
  const pill = document.getElementById("env-status-pill");
  const mini = document.getElementById("sidebar-sdk-summary");
  if (env.is_ready_to_run) {
    pill.textContent = "Ready";
    pill.className = "status-pill ready";
    mini.textContent = `${state.avds.length} device(s) • ${env.installed_system_images.length} image(s)`;
  } else {
    pill.textContent = "Setup Needed";
    pill.className = "status-pill warn";
    mini.textContent = "Complete SDK & Setup to boot Android apps";
  }
}

function renderDeviceSelect() {
  const select = document.getElementById("active-device-select");
  const dot = document.getElementById("active-dot");
  const previous = select.value;
  select.innerHTML = "";

  if (state.devices.length === 0) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "No running emulator";
    select.appendChild(opt);
    dot.classList.remove("online");
    return;
  }

  for (const dev of state.devices) {
    const opt = document.createElement("option");
    opt.value = dev.serial;
    const label = dev.avd_name || dev.model || dev.state;
    opt.textContent = `${dev.serial} (${label})`;
    select.appendChild(opt);
  }
  if (state.devices.some((d) => d.serial === previous)) {
    select.value = previous;
  }
  dot.classList.add("online");
}

function renderAvds() {
  const grid = document.getElementById("avd-grid");
  grid.innerHTML = "";

  if (state.avds.length === 0) {
    grid.innerHTML = `
      <div class="glass-card" style="grid-column: 1 / -1; text-align:center; padding: 28px;">
        <div style="font-size:15px; font-weight:600;">No Virtual Android Devices Yet</div>
        <div class="muted" style="margin-top:6px;">Click <b>+ New Device</b> to create a Pixel Android device.</div>
      </div>`;
    return;
  }

  const runningByName = new Map();
  for (const dev of state.devices) {
    if (dev.avd_name) runningByName.set(dev.avd_name, dev);
  }

  for (const avd of state.avds) {
    const running = runningByName.get(avd.name);
    const card = document.createElement("div");
    card.className = "glass-card avd-card";

    const statusBadge = running
      ? `<span class="badge running">${running.boot_completed ? "Running" : "Booting"} • ${running.serial}</span>`
      : `<span class="badge">Stopped</span>`;

    card.innerHTML = `
      <div class="avd-top">
        <div>
          <div class="avd-name">${escapeHtml(avd.name)}</div>
          <div class="muted">${escapeHtml(avd.display_target)}</div>
        </div>
        ${statusBadge}
      </div>
      <div class="avd-meta">
        <span>ABI: ${escapeHtml(avd.abi)}</span>
        <span>• RAM: ${avd.ram_mb} MB</span>
        <span>• CPU: ${avd.cpu_cores || 4} cores</span>
        <span>• Disk: ${escapeHtml(avd.disk_size)}</span>
      </div>
      <div class="avd-actions">
        <button class="glass-btn accent" data-launch="${escapeAttr(avd.name)}" style="flex:1">
          ${running ? "Focus / Relaunch" : "Launch Android"}
        </button>
        <button class="glass-btn" data-hw="${escapeAttr(avd.name)}">Hardware</button>
        <button class="glass-btn danger" data-delete="${escapeAttr(avd.name)}">Delete</button>
      </div>
    `;
    grid.appendChild(card);
  }

  grid.querySelectorAll("[data-launch]").forEach((btn) => {
    btn.addEventListener("click", () => launchAvd(btn.dataset.launch));
  });
  grid.querySelectorAll("[data-hw]").forEach((btn) => {
    btn.addEventListener("click", () => openEditHardwareModal(btn.dataset.hw));
  });
  grid.querySelectorAll("[data-delete]").forEach((btn) => {
    btn.addEventListener("click", () => deleteAvd(btn.dataset.delete));
  });
}

function renderSetupChecklist() {
  const env = state.env;
  const items = [
    {
      title: "Java JDK (17+)",
      ok: env.has_java,
      detail: env.has_java ? `${env.java_version || "Detected"} — ${env.java_path}` : "Not found",
    },
    {
      title: "SDK Command-Line Tools",
      ok: env.has_sdk_tools,
      detail: env.has_sdk_tools ? env.sdkmanager_path : "Not installed",
    },
    {
      title: "Android Emulator",
      ok: env.has_emulator,
      detail: env.has_emulator ? env.emulator_path : "Not installed",
    },
    {
      title: "ADB Platform-Tools",
      ok: env.has_adb,
      detail: env.has_adb ? env.adb_path : "Not installed",
    },
    {
      title: "System Images",
      ok: env.installed_system_images.length > 0,
      detail: env.installed_system_images.length
        ? env.installed_system_images.join(", ")
        : "None installed",
    },
    {
      title: "Virtualization",
      ok: !env.virtualization_hint.toLowerCase().includes("disabled"),
      detail: env.virtualization_hint,
    },
  ];

  const container = document.getElementById("setup-checklist");
  container.innerHTML = items
    .map(
      (item) => `
      <div class="glass-card check-card">
        <div>
          <div class="check-title">${escapeHtml(item.title)}</div>
          <div class="check-detail">${escapeHtml(item.detail)}</div>
        </div>
        <span class="badge ${item.ok ? "running" : ""}">${item.ok ? "OK" : "Missing"}</span>
      </div>`
    )
    .join("");
}

function renderWebcams() {
  const sel = document.getElementById("opt-camera");
  const prev = sel.value;
  const opts = [];
  for (const cam of state.webcams) {
    opts.push(`<option value="${escapeAttr(cam.label)}">${escapeHtml(cam.name)} (${escapeHtml(cam.label)})</option>`);
  }
  if (state.webcams.length === 0) {
    opts.push(`<option value="webcam0">Host Webcam (webcam0)</option>`);
  }
  opts.push(`<option value="emulated">Emulated Camera</option>`);
  opts.push(`<option value="virtualscene">Virtual Scene</option>`);
  opts.push(`<option value="none">Disabled</option>`);
  sel.innerHTML = opts.join("");
  if (Array.from(sel.options).some((o) => o.value === prev)) {
    sel.value = prev;
  }
}

async function launchAvd(name) {
  const cam = document.getElementById("opt-camera").value;
  const opts = {
    gpu_mode: document.getElementById("opt-gpu").value,
    camera_front: cam,
    camera_back: cam,
    enable_mic: document.getElementById("opt-enable-mic").checked,
    fullscreen_cinema: document.getElementById("opt-fullscreen-cinema").checked,
    cold_boot: document.getElementById("opt-cold-boot").checked,
    wipe_data: document.getElementById("opt-wipe-data").checked,
    no_audio: document.getElementById("opt-no-audio").checked,
  };
  showToast(`Launching ${name}...`);
  const res = await api().launch_avd(name, opts);
  if (!res.ok) {
    showToast(`Error: ${res.error}`);
    return;
  }
  setTimeout(() => refreshAll(false), 3500);
  setTimeout(() => refreshAll(false), 9000);
}

async function restartActiveDevice() {
  const serial = getActiveSerial();
  if (!serial) return showToast("No running tablet selected.");
  const res = await api().restart_device(serial);
  if (!res.ok) return showToast(`Error: ${res.error}`);
  showToast(`Restarting ${serial}...`);
  setTimeout(() => refreshAll(false), 5000);
}

async function shutdownActiveDevice() {
  const serial = getActiveSerial();
  if (!serial) return showToast("No running tablet selected.");
  const res = await api().shutdown_device(serial);
  if (!res.ok) return showToast(`Error: ${res.error}`);
  showToast(`Shutting down ${serial}...`);
  setTimeout(() => refreshAll(false), 2000);
}

async function deleteAvd(name) {
  if (!confirm(`Delete virtual device "${name}" and its stored data?`)) return;
  const res = await api().delete_avd(name);
  if (!res.ok) return showToast(`Error: ${res.error}`);
  showToast(`Deleted ${name}`);
  await refreshAll(false);
}

function openCreateModal() {
  if (!state.env || state.env.installed_system_images.length === 0) {
    showToast("Install an Android system image in SDK & Setup first.");
    switchTab("setup");
    return;
  }
  const sel = document.getElementById("new-avd-image");
  sel.innerHTML = state.env.installed_system_images
    .map((img) => `<option value="${escapeAttr(img)}">${escapeHtml(img)}</option>`)
    .join("");
  document.getElementById("create-avd-modal").classList.remove("hidden");
}

async function submitCreateAvd() {
  const payload = {
    name: document.getElementById("new-avd-name").value.trim(),
    device_id: document.getElementById("new-avd-profile").value,
    system_image: document.getElementById("new-avd-image").value,
    ram_mb: parseInt(document.getElementById("new-avd-ram").value, 10) || 4096,
    disk_size: document.getElementById("new-avd-disk").value,
  };
  if (!payload.name) return showToast("Enter a device name.");
  document.getElementById("create-avd-modal").classList.add("hidden");
  showToast(`Creating ${payload.name}...`);
  const res = await api().create_avd(payload);
  if (!res.ok) return showToast(`Error: ${res.error}`);
  showToast(`Created ${payload.name}`);
  await refreshAll(false);
}

let editingHwAvdName = null;

function openEditHardwareModal(name) {
  const avd = state.avds.find((a) => a.name === name);
  if (!avd) return;
  editingHwAvdName = name;
  document.getElementById("hw-modal-title").textContent = `Edit Hardware — ${name}`;
  document.getElementById("hw-avd-ram").value = String(avd.ram_mb || 4096);
  document.getElementById("hw-avd-cpu").value = String(avd.cpu_cores || 4);
  const diskSel = document.getElementById("hw-avd-disk");
  if (!Array.from(diskSel.options).some((o) => o.value === avd.disk_size)) {
    const opt = document.createElement("option");
    opt.value = avd.disk_size;
    opt.textContent = avd.disk_size;
    diskSel.prepend(opt);
  }
  diskSel.value = avd.disk_size;
  document.getElementById("edit-hw-modal").classList.remove("hidden");
}

async function submitEditHardware() {
  if (!editingHwAvdName) return;
  const payload = {
    name: editingHwAvdName,
    ram_mb: parseInt(document.getElementById("hw-avd-ram").value, 10) || 4096,
    cpu_cores: parseInt(document.getElementById("hw-avd-cpu").value, 10) || 4,
    disk_size: document.getElementById("hw-avd-disk").value,
  };
  document.getElementById("edit-hw-modal").classList.add("hidden");
  showToast(`Updating ${payload.name} hardware...`);
  const res = await api().update_avd_hardware(payload);
  if (!res.ok) return showToast(`Error: ${res.error}`);
  showToast(`Hardware updated for ${payload.name} (apps & logins kept)!`);
  await refreshAll(false);
}

async function browseApks() {
  const res = await api().pick_apk_files();
  if (res.ok && res.paths.length > 0) {
    state.selectedApks = res.paths;
    document.getElementById("selected-apk-label").textContent = res.paths.join(" ; ");
  }
}

async function installSelectedApks() {
  const serial = getActiveSerial();
  if (!serial) return showToast("Boot an emulator first.");
  if (state.selectedApks.length === 0) return showToast("Choose an .apk file first.");
  const grant = document.getElementById("opt-grant-perms").checked;
  showToast("Installing APK...");
  const res = await api().install_apks(serial, state.selectedApks, grant);
  if (!res.ok) return showToast(`Install failed: ${res.error}`);
  showToast("APK installed!");
  await refreshApps();
}

async function refreshApps() {
  const serial = getActiveSerial();
  if (!serial) return;
  const includeSys = document.getElementById("opt-show-system").checked;
  const res = await api().list_apps(serial, includeSys);
  if (!res.ok) return showToast(`Error listing apps: ${res.error}`);
  state.apps = res.apps;
  renderApps();
}

function renderApps() {
  const list = document.getElementById("apps-list");
  const query = document.getElementById("app-search").value.trim().toLowerCase();
  const filtered = state.apps.filter((a) => !query || a.package_name.toLowerCase().includes(query));

  if (filtered.length === 0) {
    list.innerHTML = `<div class="glass-card muted">No matching apps found.</div>`;
    return;
  }

  list.innerHTML = filtered
    .map(
      (app) => `
      <div class="glass-card app-row">
        <div>
          <div class="app-pkg">${escapeHtml(app.package_name)}</div>
          <div class="muted">${app.is_system ? "System Package" : "Installed App"}</div>
        </div>
        <div class="app-actions">
          <button class="glass-btn accent small" data-app-launch="${escapeAttr(app.package_name)}">Launch</button>
          <button class="glass-btn small" data-app-stop="${escapeAttr(app.package_name)}">Force Stop</button>
          <button class="glass-btn small" data-app-clear="${escapeAttr(app.package_name)}">Clear Data</button>
          <button class="glass-btn danger small" data-app-uninstall="${escapeAttr(app.package_name)}">Uninstall</button>
        </div>
      </div>`
    )
    .join("");

  list.querySelectorAll("[data-app-launch]").forEach((b) =>
    b.addEventListener("click", () => appAction("launch_app", b.dataset.appLaunch))
  );
  list.querySelectorAll("[data-app-stop]").forEach((b) =>
    b.addEventListener("click", () => appAction("force_stop_app", b.dataset.appStop))
  );
  list.querySelectorAll("[data-app-clear]").forEach((b) =>
    b.addEventListener("click", () => appAction("clear_app_data", b.dataset.appClear))
  );
  list.querySelectorAll("[data-app-uninstall]").forEach((b) =>
    b.addEventListener("click", () => appAction("uninstall_app", b.dataset.appUninstall))
  );
}

async function appAction(method, pkg) {
  const serial = getActiveSerial();
  if (!serial) return showToast("No running device.");
  if (method === "uninstall_app" && !confirm(`Uninstall ${pkg}?`)) return;
  if (method === "clear_app_data" && !confirm(`Clear all data for ${pkg}?`)) return;
  const res = await api()[method](serial, pkg);
  if (!res.ok) return showToast(`Error: ${res.error}`);
  showToast(`${pkg}: done`);
  if (method === "uninstall_app") await refreshApps();
}

async function pollLogs() {
  try {
    const res = await api().get_logs(state.logOffset);
    if (res.lines.length > 0) {
      const pre = document.getElementById("log-output");
      pre.textContent += res.lines.join("\n") + "\n";
      pre.scrollTop = pre.scrollHeight;
      state.logOffset = res.next_offset;
    }
  } catch {
    // Ignore transient polling errors during shutdown
  }
}

function escapeHtml(str) {
  return String(str ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
}
function escapeAttr(str) {
  return escapeHtml(str);
}

function wireEvents() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.getElementById("btn-min").addEventListener("click", () => api().window_minimize());
  document.getElementById("btn-max").addEventListener("click", async () => {
    await api().window_toggle_maximize();
  });
  document.getElementById("btn-fullscreen").addEventListener("click", async () => {
    await api().window_toggle_fullscreen();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "F11") {
      e.preventDefault();
      api().window_toggle_fullscreen();
    }
  });
  document.getElementById("btn-close").addEventListener("click", () => api().window_close());
  document.getElementById("btn-refresh").addEventListener("click", () => refreshAll(false));
  document.getElementById("active-device-select").addEventListener("change", () => refreshApps());

  document.getElementById("btn-toggle-log").addEventListener("click", () => {
    document.getElementById("log-drawer").classList.toggle("collapsed");
  });
  document.getElementById("btn-clear-log").addEventListener("click", async () => {
    await api().clear_logs();
    state.logOffset = 0;
    document.getElementById("log-output").textContent = "";
  });

  document.getElementById("btn-open-create-avd").addEventListener("click", openCreateModal);
  document.getElementById("btn-cancel-avd").addEventListener("click", () =>
    document.getElementById("create-avd-modal").classList.add("hidden")
  );
  document.getElementById("btn-submit-avd").addEventListener("click", submitCreateAvd);
  document.getElementById("btn-cancel-hw").addEventListener("click", () =>
    document.getElementById("edit-hw-modal").classList.add("hidden")
  );
  document.getElementById("btn-submit-hw").addEventListener("click", submitEditHardware);
  document.getElementById("btn-restart-active").addEventListener("click", restartActiveDevice);
  document.getElementById("btn-shutdown-active").addEventListener("click", shutdownActiveDevice);
  document.getElementById("btn-ctrl-reboot").addEventListener("click", restartActiveDevice);
  document.getElementById("btn-ctrl-shutdown").addEventListener("click", shutdownActiveDevice);
  const enterEmuFs = async () => {
    const res = await api().enter_emulator_fullscreen(null);
    if (!res.ok) showToast(res.error || "No running emulator window found.");
    else showToast("Emulator Fullscreen ON");
  };
  const exitEmuFs = async () => {
    const res = await api().exit_emulator_fullscreen();
    if (!res.ok) showToast(res.error || "No running emulator window found.");
    else showToast("Emulator Windowed Mode");
  };
  document.getElementById("btn-emu-fullscreen").addEventListener("click", enterEmuFs);
  document.getElementById("btn-emu-windowed").addEventListener("click", exitEmuFs);
  document.getElementById("btn-ctrl-emu-fullscreen").addEventListener("click", enterEmuFs);
  document.getElementById("btn-ctrl-emu-windowed").addEventListener("click", exitEmuFs);

  document.getElementById("btn-browse-apk").addEventListener("click", browseApks);
  document.getElementById("btn-install-apk").addEventListener("click", installSelectedApks);
  document.getElementById("app-search").addEventListener("input", renderApps);
  document.getElementById("opt-show-system").addEventListener("change", refreshApps);
  document.getElementById("btn-refresh-apps").addEventListener("click", refreshApps);

  // Visual drag-and-drop styling on APK dropzone
  const dropzone = document.getElementById("apk-dropzone");
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    const files = Array.from(e.dataTransfer?.files || []);
    const paths = files.map((f) => f.pywebviewFullPath || f.path).filter(Boolean);
    if (paths.length > 0) {
      state.selectedApks = paths;
      document.getElementById("selected-apk-label").textContent = paths.join(" ; ");
    }
  });

  // Controls
  document.querySelectorAll("[data-key]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const serial = getActiveSerial();
      if (!serial) return showToast("No running device.");
      const res = await api().send_key(serial, btn.dataset.key);
      if (!res.ok) showToast(`Error: ${res.error}`);
    });
  });

  document.getElementById("btn-rot-portrait").addEventListener("click", async () => {
    const serial = getActiveSerial();
    if (!serial) return showToast("No running device.");
    await api().set_rotation(serial, false);
  });
  document.getElementById("btn-rot-landscape").addEventListener("click", async () => {
    const serial = getActiveSerial();
    if (!serial) return showToast("No running device.");
    await api().set_rotation(serial, true);
  });
  document.getElementById("btn-send-text").addEventListener("click", async () => {
    const serial = getActiveSerial();
    const text = document.getElementById("ctrl-text-input").value;
    if (!serial || !text) return;
    await api().send_text(serial, text);
    showToast("Sent text");
  });
  document.getElementById("btn-open-url").addEventListener("click", async () => {
    const serial = getActiveSerial();
    const url = document.getElementById("ctrl-url-input").value.trim();
    if (!serial || !url) return;
    await api().open_url(serial, url);
    showToast("Opened URL");
  });
  document.getElementById("btn-push-file").addEventListener("click", async () => {
    const serial = getActiveSerial();
    if (!serial) return showToast("No running device.");
    const res = await api().push_file_dialog(serial);
    if (!res.ok && res.error) showToast(`Error: ${res.error}`);
    else if (res.ok) showToast("File pushed to /sdcard/Download");
  });
  document.getElementById("btn-screenshot").addEventListener("click", async () => {
    const serial = getActiveSerial();
    if (!serial) return showToast("No running device.");
    const res = await api().capture_screenshot(serial);
    if (!res.ok) {
      if (res.error) showToast(`Error: ${res.error}`);
      return;
    }
    const wrap = document.getElementById("screenshot-preview-wrap");
    document.getElementById("screenshot-preview-img").src = res.data_url;
    document.getElementById("screenshot-path-label").textContent = `Saved: ${res.path}`;
    wrap.classList.remove("hidden");
    showToast("Screenshot captured!");
  });

  // Setup tab
  document.getElementById("btn-rescan-sdk").addEventListener("click", () => refreshAll(false));
  document.getElementById("btn-browse-sdk").addEventListener("click", async () => {
    const res = await api().pick_sdk_folder();
    if (res.ok && res.path) {
      document.getElementById("sdk-path-input").value = res.path;
      await refreshAll(false);
    }
  });
  document.getElementById("btn-install-java").addEventListener("click", async () => {
    showToast("Installing OpenJDK 17 (check Activity Log)...");
    const res = await api().install_java();
    if (!res.ok) showToast(`Error: ${res.error}`);
    else showToast("OpenJDK 17 installed!");
    await refreshAll(false);
  });
  document.getElementById("btn-install-cmdline").addEventListener("click", async () => {
    const sdk = document.getElementById("sdk-path-input").value.trim();
    showToast("Downloading Command-Line Tools...");
    const res = await api().install_cmdline_tools(sdk);
    if (!res.ok) showToast(`Error: ${res.error}`);
    else showToast("Command-Line Tools installed!");
    await refreshAll(false);
  });
  document.getElementById("btn-install-sdk-pkgs").addEventListener("click", async () => {
    const sdk = document.getElementById("sdk-path-input").value.trim();
    const apiLevel = document.getElementById("install-api").value;
    const variant = document.getElementById("install-variant").value;
    showToast("Installing Emulator & System Image (may take a few minutes)...");
    const res = await api().install_emulator_stack(sdk, apiLevel, variant);
    if (!res.ok) showToast(`Error: ${res.error}`);
    else showToast("Emulator & System Image ready!");
    await refreshAll(false);
  });

  wireKeymapper();
}

// ------------------------------------------------------------------ Game Keymapper

async function loadKeymaps() {
  const res = await api().get_keymaps();
  if (!res.ok) return;
  state.keymaps = res.profiles || [];
  state.kmArmed = Boolean(res.armed);

  const sel = document.getElementById("km-profile-select");
  const prev = state.activeKeymap ? state.activeKeymap.name : sel.value;
  sel.innerHTML = state.keymaps
    .map((p) => `<option value="${escapeAttr(p.name)}">${escapeHtml(p.name)}</option>`)
    .join("");

  if (state.keymaps.length > 0) {
    const matched = state.keymaps.find((p) => p.name === prev) || state.keymaps[0];
    sel.value = matched.name;
    state.activeKeymap = JSON.parse(JSON.stringify(matched));
  } else {
    state.activeKeymap = { name: "Custom", bindings: [] };
  }
  renderKeymapPins();
  updateKeymapArmButton();
}

function updateKeymapArmButton() {
  const btn = document.getElementById("btn-km-arm");
  if (state.kmArmed) {
    btn.textContent = "Keymapper ARMED (Click to Stop)";
    btn.classList.remove("accent");
    btn.classList.add("danger");
  } else {
    btn.textContent = "Arm Keymapper (F1)";
    btn.classList.remove("danger");
    btn.classList.add("accent");
  }
}

function setKmModeBanner(text) {
  const banner = document.getElementById("km-mode-banner");
  if (!text) {
    banner.classList.add("hidden");
    banner.textContent = "";
  } else {
    banner.textContent = text;
    banner.classList.remove("hidden");
  }
}

function renderKeymapPins() {
  const overlay = document.getElementById("keymap-overlay");
  overlay.innerHTML = "";
  if (!state.activeKeymap) return;

  for (const b of state.activeKeymap.bindings) {
    const el = document.createElement("div");
    el.className = `km-pin ${b.kind}`;
    el.style.left = `${(b.nx * 100).toFixed(2)}%`;
    el.style.top = `${(b.ny * 100).toFixed(2)}%`;

    if (b.kind === "wasd") {
      el.innerHTML = `<span>WASD</span><span style="font-size:10px;opacity:0.75">Move</span><button class="km-pin-del" title="Remove">&times;</button>`;
    } else if (b.kind === "aim") {
      el.innerHTML = `<span>&#x1F3AF; ${escapeHtml(b.label)}</span><button class="km-pin-del" title="Remove">&times;</button>`;
    } else {
      el.innerHTML = `<span><b>${escapeHtml(b.key)}</b> ${escapeHtml(b.label)}</span><button class="km-pin-del" title="Remove">&times;</button>`;
    }

    el.querySelector(".km-pin-del").addEventListener("click", (e) => {
      e.stopPropagation();
      state.activeKeymap.bindings = state.activeKeymap.bindings.filter((x) => x.id !== b.id);
      renderKeymapPins();
    });

    // Drag to reposition pin on canvas
    el.addEventListener("mousedown", (e) => {
      if (e.target.classList.contains("km-pin-del")) return;
      e.stopPropagation();
      const canvas = document.getElementById("keymap-canvas");
      const onMove = (mv) => {
        const rect = canvas.getBoundingClientRect();
        b.nx = Math.max(0.02, Math.min(0.98, (mv.clientX - rect.left) / rect.width));
        b.ny = Math.max(0.02, Math.min(0.98, (mv.clientY - rect.top) / rect.height));
        el.style.left = `${(b.nx * 100).toFixed(2)}%`;
        el.style.top = `${(b.ny * 100).toFixed(2)}%`;
      };
      const onUp = () => {
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });

    overlay.appendChild(el);
  }
}

function normalizeBrowserKey(e) {
  const k = e.key.toUpperCase();
  if (k === " ") return "SPACE";
  if (k === "CONTROL") return "CTRL";
  if (k === "ARROWUP") return "UP";
  if (k === "ARROWDOWN") return "DOWN";
  if (k === "ARROWLEFT") return "LEFT";
  if (k === "ARROWRIGHT") return "RIGHT";
  if (/^[A-Z0-9]$/.test(k)) return k;
  if (["TAB", "ENTER", "SHIFT", "ALT", "ESC", "F3", "F4"].includes(k)) return k;
  return null;
}

function wireKeymapper() {
  document.getElementById("km-profile-select").addEventListener("change", (e) => {
    const found = state.keymaps.find((p) => p.name === e.target.value);
    if (found) {
      state.activeKeymap = JSON.parse(JSON.stringify(found));
      renderKeymapPins();
    }
  });

  document.getElementById("btn-km-new").addEventListener("click", () => {
    const name = prompt("Enter new game profile name (e.g. BGMI, Asphalt9):", "My_Game");
    if (!name || !name.trim()) return;
    state.activeKeymap = { name: name.trim(), bindings: [] };
    const sel = document.getElementById("km-profile-select");
    const opt = document.createElement("option");
    opt.value = state.activeKeymap.name;
    opt.textContent = state.activeKeymap.name;
    sel.appendChild(opt);
    sel.value = state.activeKeymap.name;
    renderKeymapPins();
  });

  document.getElementById("btn-km-save").addEventListener("click", async () => {
    if (!state.activeKeymap) return;
    const res = await api().save_keymap(state.activeKeymap);
    if (!res.ok) return showToast(`Save failed: ${res.error}`);
    showToast(`Saved profile "${res.name}"`);
    await loadKeymaps();
  });

  document.getElementById("btn-km-delete").addEventListener("click", async () => {
    if (!state.activeKeymap) return;
    if (!confirm(`Delete keymap "${state.activeKeymap.name}"?`)) return;
    await api().delete_keymap(state.activeKeymap.name);
    await loadKeymaps();
  });

  document.getElementById("btn-km-clear").addEventListener("click", () => {
    if (!state.activeKeymap) return;
    state.activeKeymap.bindings = [];
    renderKeymapPins();
  });

  document.getElementById("btn-km-add-tap").addEventListener("click", () => {
    state.kmPlaceMode = "tap";
    state.kmPendingClick = null;
    setKmModeBanner("Step 1: Click on the game screen where the Android button is located.");
  });

  document.getElementById("btn-km-add-wasd").addEventListener("click", () => {
    state.kmPlaceMode = "wasd";
    state.kmPendingClick = null;
    setKmModeBanner("Click on the game screen over the virtual joystick to place the WASD pad.");
  });

  document.getElementById("btn-km-add-aim").addEventListener("click", () => {
    state.kmPlaceMode = "aim";
    state.kmPendingClick = null;
    setKmModeBanner("Click on the right side of the game screen to place the Mouse Aim Look pad.");
  });

  const canvas = document.getElementById("keymap-canvas");
  canvas.addEventListener("click", (e) => {
    if (state.kmPendingClick && state.activeKeymap) {
      const { nx, ny } = state.kmPendingClick;
      state.kmPendingClick = null;
      state.kmPlaceMode = null;
      setKmModeBanner("");
      state.activeKeymap.bindings.push({
        id: `tap_${Date.now()}`,
        kind: "tap",
        label: "Fire / Click",
        key: "LMB",
        nx,
        ny,
        radius: 0.10,
        sensitivity: 1.0,
      });
      renderKeymapPins();
      return;
    }
    if (!state.kmPlaceMode || !state.activeKeymap) return;
    const rect = canvas.getBoundingClientRect();
    const nx = Math.max(0.03, Math.min(0.97, (e.clientX - rect.left) / rect.width));
    const ny = Math.max(0.03, Math.min(0.97, (e.clientY - rect.top) / rect.height));

    if (state.kmPlaceMode === "wasd") {
      state.activeKeymap.bindings = state.activeKeymap.bindings.filter((b) => b.kind !== "wasd");
      state.activeKeymap.bindings.push({
        id: `wasd_${Date.now()}`,
        kind: "wasd",
        label: "Move",
        key: "WASD",
        nx,
        ny,
        radius: 0.10,
        sensitivity: 1.0,
      });
      state.kmPlaceMode = null;
      setKmModeBanner("");
      renderKeymapPins();
      return;
    }

    if (state.kmPlaceMode === "aim") {
      state.activeKeymap.bindings = state.activeKeymap.bindings.filter((b) => b.kind !== "aim");
      state.activeKeymap.bindings.push({
        id: `aim_${Date.now()}`,
        kind: "aim",
        label: "Mouse Aim (F2)",
        key: "MOUSE",
        nx,
        ny,
        radius: 0.10,
        sensitivity: 1.6,
      });
      state.kmPlaceMode = null;
      setKmModeBanner("");
      renderKeymapPins();
      return;
    }

    if (state.kmPlaceMode === "tap") {
      state.kmPendingClick = { nx, ny };
      setKmModeBanner("Step 2: Press any keyboard key, Left-Click for LMB, or Right-Click for RMB.");
    }
  });

  window.addEventListener("keydown", (e) => {
    if (!state.kmPendingClick || !state.activeKeymap) return;
    const keyName = normalizeBrowserKey(e);
    if (!keyName) return;
    e.preventDefault();
    const { nx, ny } = state.kmPendingClick;
    state.kmPendingClick = null;
    state.kmPlaceMode = null;
    setKmModeBanner("");
    const label = prompt(`Action label for [${keyName}] (optional):`, keyName) || keyName;
    state.activeKeymap.bindings.push({
      id: `tap_${Date.now()}`,
      kind: "tap",
      label: label.trim(),
      key: keyName,
      nx,
      ny,
      radius: 0.10,
      sensitivity: 1.0,
    });
    renderKeymapPins();
  });

  canvas.addEventListener("contextmenu", (e) => {
    if (!state.kmPendingClick || !state.activeKeymap) return;
    e.preventDefault();
    const { nx, ny } = state.kmPendingClick;
    state.kmPendingClick = null;
    state.kmPlaceMode = null;
    setKmModeBanner("");
    state.activeKeymap.bindings.push({
      id: `tap_${Date.now()}`,
      kind: "tap",
      label: "Scope",
      key: "RMB",
      nx,
      ny,
      radius: 0.10,
      sensitivity: 1.0,
    });
    renderKeymapPins();
  });

  document.getElementById("btn-km-overlay").addEventListener("click", async () => {
    const res = await api().open_keymap_overlay();
    if (!res.ok) showToast(res.error || "Launch Android tablet first.");
  });

  document.getElementById("btn-km-capture").addEventListener("click", async () => {
    const serial = getActiveSerial();
    if (!serial) return showToast("Boot the tablet first to capture the game screen.");
    showToast("Capturing game screen...");
    const res = await api().capture_game_frame(serial);
    if (!res.ok) return showToast(`Capture failed: ${res.error}`);
    const img = document.getElementById("keymap-bg-img");
    img.src = res.data_url;
    img.classList.remove("hidden");
    document.getElementById("keymap-empty-hint").classList.add("hidden");
  });

  document.getElementById("btn-km-arm").addEventListener("click", async () => {
    if (state.kmArmed) {
      await api().stop_keymapper();
      state.kmArmed = false;
      updateKeymapArmButton();
      showToast("Keymapper stopped.");
      return;
    }
    const serial = getActiveSerial();
    if (!serial) return showToast("Boot the tablet first.");
    if (!state.activeKeymap) return;
    await api().save_keymap(state.activeKeymap);
    const res = await api().start_keymapper(serial, state.activeKeymap);
    if (!res.ok) return showToast(`Error: ${res.error}`);
    state.kmArmed = true;
    updateKeymapArmButton();
    showToast("Keymapper ARMED! Focus Android window and play (F1: Pause, F2: Mouse Aim).");
  });
}

window.addEventListener("pywebviewready", async () => {
  wireEvents();
  await refreshAll(true);
  await loadKeymaps();
  setInterval(pollLogs, 700);
});
