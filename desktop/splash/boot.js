// Called by the shell (main.rs) if the core does not start within 90 s.
window.jarvisBootFailed = function () {
  document.body.classList.add("failed");
  document.getElementById("status").textContent = "Çekirdek başlatılamadı";
  document.getElementById("hint").hidden = false;
};
