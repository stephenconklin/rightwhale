#!/usr/bin/env bash
# oci_inventory.sh: print the current rightwhale OCI resources (names, OCIDs, IPs,
# rules) as Markdown, to paste into HOSTING_OCI.md section 1. Read-only.
# Run in OCI Cloud Shell:  ./oci_inventory.sh > inventory.md
set -euo pipefail
C="${COMPARTMENT_ID:-ocid1.tenancy.oc1..aaaaaaaalhhtnbsjzg2fbg3acjgyfrzodra425r7qaqyufpkkqnev7whjv4a}"
export OCI_CLI_REGION="${OCI_CLI_REGION:-us-ashburn-1}"
j() { oci "$@" 2>/dev/null || echo '{"data":[]}'; }

echo "Inventory taken $(date -u '+%Y-%m-%d %H:%M UTC'), region $OCI_CLI_REGION"
echo
echo "| Resource | Name | OCID | Details |"
echo "|---|---|---|---|"

j network vcn list --compartment-id "$C" --lifecycle-state AVAILABLE | jq -r '.data[] |
  "| VCN | \(."display-name") | `\(.id)` | \(."cidr-blocks"|join(", ")), DNS \(."dns-label") |"'
for VCN in $(j network vcn list --compartment-id "$C" --lifecycle-state AVAILABLE | jq -r '.data[].id'); do
  j network subnet list --compartment-id "$C" --vcn-id "$VCN" | jq -r '.data[] |
    "| Subnet | \(."display-name") | `\(.id)` | \(."cidr-block"), public IPs \(if ."prohibit-public-ip-on-vnic" then "no" else "yes" end), DNS \(."dns-label") |"'
  j network internet-gateway list --compartment-id "$C" --vcn-id "$VCN" | jq -r '.data[] |
    "| Internet gateway | \(."display-name") | `\(.id)` | enabled \(."is-enabled") |"'
  j network route-table list --compartment-id "$C" --vcn-id "$VCN" | jq -r '.data[] |
    "| Route table | \(."display-name") | `\(.id)` | \([."route-rules"[] | "\(.destination) -> \(."network-entity-id"[0:30])…"] | join("; ")) |"'
  j network security-list list --compartment-id "$C" --vcn-id "$VCN" | jq -r '.data[] |
    "| Security list | \(."display-name") | `\(.id)` | ingress: \([."ingress-security-rules"[] |
      "\(.source) \({"6":"tcp","17":"udp","1":"icmp","all":"all"}[.protocol] // .protocol)" +
      (if ."tcp-options" then " \(."tcp-options"."destination-port-range".min)" elif ."udp-options" then " \(."udp-options"."destination-port-range".min)" else "" end)
    ] | join(", ")) |"'
done

j compute instance list --compartment-id "$C" | jq -r '.data[] | select(."lifecycle-state" != "TERMINATED") |
  "| Instance | \(."display-name") | `\(.id)` | \(."lifecycle-state"), \(."availability-domain"), \(."fault-domain"), \(.shape) \(."shape-config".ocpus) OCPU / \(."shape-config"."memory-in-gbs") GB |"'
for INST in $(j compute instance list --compartment-id "$C" | jq -r '.data[] | select(."lifecycle-state" != "TERMINATED") | .id'); do
  IMG=$(j compute instance get --instance-id "$INST" | jq -r '.data."source-details"."image-id" // empty')
  [[ -n "$IMG" ]] && j compute image get --image-id "$IMG" | jq -r '.data | "| Image | \(."display-name") | `\(.id)` | |"'
  AD=$(j compute instance get --instance-id "$INST" | jq -r '.data."availability-domain"')
  j compute boot-volume-attachment list --compartment-id "$C" --availability-domain "$AD" --instance-id "$INST" | jq -r '.data[] | ."boot-volume-id"' |
    while read -r BV; do j bv boot-volume get --boot-volume-id "$BV" | jq -r '.data |
      "| Boot volume | \(."display-name") | `\(.id)` | \(."size-in-gbs") GB, \(."vpus-per-gb") VPUs/GB |"'; done
  for VNIC in $(j compute vnic-attachment list --compartment-id "$C" --instance-id "$INST" | jq -r '.data[]."vnic-id"'); do
    j network vnic get --vnic-id "$VNIC" | jq -r '.data |
      "| VNIC | \(."display-name") | `\(.id)` | private \(."private-ip"), public \(."public-ip" // "none"), MAC \(."mac-address") |"'
  done
  j compute volume-attachment list --compartment-id "$C" --instance-id "$INST" | jq -r '.data[] | select(."lifecycle-state"=="ATTACHED") |
    "| Volume attachment | \(."display-name") | `\(.id)` | \(."attachment-type"), \(if ."is-read-only" then "read-only" else "read/write" end), device \(.device // "none") |"'
done
j bv volume list --compartment-id "$C" | jq -r '.data[] | select(."lifecycle-state"=="AVAILABLE") |
  "| Block volume | \(."display-name") | `\(.id)` | \(."size-in-gbs") GB, \(."vpus-per-gb") VPUs/GB, \(."availability-domain") |"'
j network public-ip list --compartment-id "$C" --scope REGION --lifetime RESERVED | jq -r '.data[] |
  "| Reserved public IP | \(."display-name") | `\(.id)` | \(."ip-address"), \(."lifecycle-state") |"'
j resource-manager stack list --compartment-id "$C" | jq -r '.data[] |
  "| RM stack | \(."display-name") | `\(.id)` | \(."lifecycle-state") |"'
