$ErrorActionPreference = "Stop"

$downloads = @(
    @{ Url = "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css"; Dest = "static/vendor/bootstrap/bootstrap.min.css" },
    @{ Url = "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"; Dest = "static/vendor/bootstrap/bootstrap.bundle.min.js" },
    @{ Url = "https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.5.2/css/all.min.css"; Dest = "static/vendor/fontawesome/css/all.min.css" },
    @{ Url = "https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.5.2/webfonts/fa-solid-900.woff2"; Dest = "static/vendor/fontawesome/webfonts/fa-solid-900.woff2" },
    @{ Url = "https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.5.2/webfonts/fa-regular-400.woff2"; Dest = "static/vendor/fontawesome/webfonts/fa-regular-400.woff2" },
    @{ Url = "https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.5.2/webfonts/fa-brands-400.woff2"; Dest = "static/vendor/fontawesome/webfonts/fa-brands-400.woff2" },
    @{ Url = "https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"; Dest = "static/vendor/chartjs/chart.umd.min.js" },
    @{ Url = "https://cdn.jsdelivr.net/npm/cytoscape@3.29.2/dist/cytoscape.min.js"; Dest = "static/vendor/cytoscape/cytoscape.min.js" }
)

foreach ($item in $downloads) {
    $dir = Split-Path -Parent $item.Dest
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    Write-Host "Downloading $($item.Dest)..."
    & curl.exe -fsSL --retry 3 --connect-timeout 15 $item.Url -o $item.Dest
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to download $($item.Url)"
    }
}
Write-Host "Vendor assets downloaded successfully."
