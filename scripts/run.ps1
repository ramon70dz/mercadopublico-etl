param(
    [Parameter(Mandatory=$true)]
    [string]$Fecha,

    [string]$Estado = "todos",

    [string]$Mode = "upsert",

    [int]$BulkBatchSize = 1000
)

Write-Host "Running pipeline for $Fecha ($Estado)"

python -m mercadopublico_etl.cli run `
    --fecha $Fecha `
    --estado $Estado `
    --mode $Mode `
    --bulk-batch-size $BulkBatchSize

Write-Host "Pipeline finished."
