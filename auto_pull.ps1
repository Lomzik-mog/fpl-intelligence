# Авто-pull после прогона робота
$repo = "C:\Users\Vladi\Desktop\fpl-intelligence"
$log = "$repo\auto_pull.log"

try {
    Set-Location $repo
    
    # Отменяем локальные изменения в data/ (они принадлежат роботу)
    git checkout -- data/ 2>&1 | Out-Null
    
    # Проверяем, есть ли что тянуть
    git fetch origin main 2>&1 | Out-Null
    $local = git rev-parse HEAD
    $remote = git rev-parse origin/main
    
    if ($local -ne $remote) {
        git pull --rebase
        $msg = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') PULLED: $local -> $remote"
    } else {
        $msg = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') up to date"
    }
} catch {
    $msg = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ERROR: $_"
}

Add-Content -Path $log -Value $msg -Encoding UTF8