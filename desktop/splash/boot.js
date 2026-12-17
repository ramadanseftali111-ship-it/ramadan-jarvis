// Called by the shell (main.rs) if the core does not start within timeout.
window.jarvisBootFailed = function (error) {
  document.body.classList.add("failed");
  document.getElementById("status").textContent = "Çekirdek başlatılamadı";
  if (error && typeof error === 'string' && error.length > 0) {
    document.getElementById("hint").textContent = `Hata: ${error}`;
  }
  document.getElementById("hint").hidden = false;
};

// Log version and startup time for diagnostics
window.jarvisBootStart = function (version) {
  const now = new Date().toISOString();
  console.log(`[${now}] MERIS ${version} starting...`);
};