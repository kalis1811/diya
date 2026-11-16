$adapters = [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
    Where-Object {
        $_.OperationalStatus -eq [System.Net.NetworkInformation.OperationalStatus]::Up -and
        $_.NetworkInterfaceType -in @(
            [System.Net.NetworkInformation.NetworkInterfaceType]::Wireless80211,
            [System.Net.NetworkInformation.NetworkInterfaceType]::Ethernet
        )
    } |
    Sort-Object @{
        Expression = {
            if ($_.NetworkInterfaceType -eq
                [System.Net.NetworkInformation.NetworkInterfaceType]::Wireless80211) { 0 } else { 1 }
        }
    }

foreach ($adapter in $adapters) {
    $properties = $adapter.GetIPProperties()
    $hasGateway = @($properties.GatewayAddresses | Where-Object {
        $_.Address.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork -and
        $_.Address.ToString() -ne '0.0.0.0'
    }).Count -gt 0
    if (-not $hasGateway) { continue }

    $address = $properties.UnicastAddresses |
        Where-Object {
            $_.Address.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork -and
            -not $_.Address.IsLoopback -and
            $_.Address.ToString() -notlike '169.254.*'
        } |
        Select-Object -First 1
    if ($address) {
        $address.Address.ToString()
        exit 0
    }
}

exit 1
