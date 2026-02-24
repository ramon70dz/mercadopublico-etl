param(
    [Parameter(Mandatory=$true)]
    [string]$From,

    [Parameter(Mandatory=$true)]
    [string]$To,

    [string]$Estado = "todos"
)

Write-Host "Running range from $From to $To"

python -m mercadopublico_etl.cli run-range `
    --from $From `
    --to $To `
    --estado $Estado

Write-Host "Range finished."
