console.log("HEmant");

const generateReportBtn = document.getElementById("generate-report");
const exportOptions = document.getElementById("export-options");

if (generateReportBtn && exportOptions) {
  generateReportBtn.addEventListener("click", function () {
    exportOptions.classList.remove("hidden");
  });
}
