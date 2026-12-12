param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]+$')][string]$Group,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9]+$')][string]$Region,
    [Parameter(Mandatory)][ValidatePattern('^Standard_[A-Za-z0-9_]+$')][string]$Size,
    [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9-]{3,55}$')][string]$DnsLabel,
    [Parameter(Mandatory)][string]$AdminPublicKey,
    [ValidatePattern('^[A-Za-z0-9]+Family$')][string]$FamilyQuota,
    [Parameter(Mandatory)][ValidatePattern('^(?:[0-9]{1,3}\.){3}[0-9]{1,3}/32$')][string]$SshSource,
    [Parameter(Mandatory)][ValidateRange(0.01,30)][decimal]$MonthlyEstimate
)
$ErrorActionPreference = 'Stop'
$vm='aq-hybrid-v1'
$nsg='aq-hybrid-v1-nsg'
$pip='aq-hybrid-v1-ip'
$pub = (Resolve-Path -LiteralPath $AdminPublicKey).Path
if (-not ((Get-Content -LiteralPath $pub -Raw) -match '^ssh-(ed25519|rsa) ')) { throw 'The file must contain an SSH public key.' }

function Azure {
    $result = & az @args --only-show-errors
    if ($LASTEXITCODE -ne 0) { throw "Azure command failed ($($args[0]) $($args[1]))." }
    $result
}
$account = Azure account show --query '{name:name,state:state,id:id}' -o json | ConvertFrom-Json
if ($account.state -ne 'Enabled' -or $account.name -ne 'Azure for Students') { throw 'Unexpected Azure subscription.' }
[void](Azure account get-access-token --resource-type arm --query expiresOn -o tsv)
$exists = Azure group exists -n $Group -o tsv
if ($exists -eq 'true') {
    $existing = Azure group show -n $Group -o json | ConvertFrom-Json
    if ($existing.tags.project -ne 'alphaquant-hybrid-v1' -or $existing.location -ne $Region) { throw 'Existing resource group is outside this deployment.' }
}
if (-not $FamilyQuota) {
    if ($Size -ne 'Standard_B1ms') { throw 'Provide the Azure family quota name for the selected VM size.' }
    $FamilyQuota = 'standardBSFamily'
}
# The regional sizes response is small. ARM also checks subscription SKU restrictions at allocation.
$sizeUrl = 'https://management.azure.com/subscriptions/{0}/providers/Microsoft.Compute/locations/{1}/vmSizes?api-version=2024-11-01' -f $account.id,$Region
$regionalSizes = Azure rest --url $sizeUrl -o json | ConvertFrom-Json
$available = $regionalSizes.value | Where-Object name -eq $Size | Select-Object -First 1
if (-not $available) { throw 'VM size is not listed for this region.' }
$cpu = [int]$available.numberOfCores
$quota = Azure vm list-usage -l $Region -o json | ConvertFrom-Json
foreach ($name in @('cores',$FamilyQuota)) {
    $limit = $quota | Where-Object { $_.name.value -ieq $name } | Select-Object -First 1
    if (-not $limit -or ($limit.limit - $limit.currentValue) -lt $cpu) { throw "Insufficient regional or family quota ($name)." }
}
if ($exists -ne 'true') {
    $networkQuota = Azure network list-usages -l $Region -o json | ConvertFrom-Json
    foreach ($name in @('PublicIPAddresses','NetworkSecurityGroups','VirtualNetworks')) {
        $limit = $networkQuota | Where-Object { $_.name.value -ieq $name } | Select-Object -First 1
        if (-not $limit -or ([int]$limit.limit - [int]$limit.currentValue) -lt 1) { throw "Insufficient network quota ($name)." }
    }
}
Write-Host "Provisioning $Size ($cpu vCPU) in $Region. Estimated USD $MonthlyEstimate per month."
Azure group create -n $Group -l $Region --tags project=alphaquant-hybrid-v1 -o none
Azure network nsg create -g $Group -n $nsg -l $Region -o none
Azure network nsg rule create -g $Group --nsg-name $nsg -n InternetHttps --priority 100 --access Allow --protocol Tcp --source-address-prefixes Internet --destination-port-ranges 80 443 -o none
Azure network nsg rule create -g $Group --nsg-name $nsg -n LaptopSsh --priority 110 --access Allow --protocol Tcp --source-address-prefixes $SshSource --destination-port-ranges 22 -o none
Azure network public-ip create -g $Group -n $pip -l $Region --sku Standard --allocation-method Static --dns-name $DnsLabel -o none
$image = if ($Size -like 'Standard_B*ps_v2' -or $Size -like 'Standard_B*pls_v2' -or $Size -like 'Standard_B*pts_v2') {
    'Canonical:ubuntu-24_04-lts:server-arm64:latest'
} else { 'Canonical:ubuntu-24_04-lts:server:latest' }
Azure vm create -g $Group -n $vm -l $Region --image $image --size $Size --os-disk-size-gb 32 --storage-sku Standard_LRS --public-ip-address $pip --nsg $nsg --nsg-rule NONE --admin-username aqadmin --authentication-type ssh --ssh-key-values $pub --query '{name:powerState,public:publicIpAddress,fqdn:fqdns}' -o json
Azure network public-ip show -g $Group -n $pip --query '{fqdn:dnsSettings.fqdn,ip:ipAddress,allocation:publicIPAllocationMethod}' -o json
