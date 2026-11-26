<?php
// day_close.php
// Closes the business day for a store and sends the day's totals to finance (SAP FI interface table).
// Called from the store manager's "Day Close" screen.

session_start();
include 'db.php';   // provides $conn (mysqli connection)

$store = $_POST['store'];                            // e.g. S01
$date  = $_POST['date'];                             // e.g. 2026-11-10
$machine_card_total = $_POST['machine_card_total'];  // keyed in by the manager from the card machine settlement slip
$user  = $_SESSION['user'];

// 1. Held bills must be cleared before the day can be closed
$res = mysqli_query($conn, "SELECT COUNT(*) AS c FROM bills
        WHERE store_code='$store' AND status='H'
        AND bill_datetime BETWEEN '$date' AND '$date'");
$row = mysqli_fetch_assoc($res);
if ($row['c'] > 0) {
    die("Cannot close day: there are held bills");
}

// 2. Tender totals (refunds reduce the totals)
$cash = 0; $card = 0; $upi = 0;
$res = mysqli_query($conn, "SELECT b.bill_type, t.tender_type, t.amount
        FROM bills b JOIN bill_tenders t ON b.bill_no = t.bill_no
        WHERE b.store_code='$store' AND b.status='C'
        AND b.bill_datetime BETWEEN '$date' AND '$date'");
while ($r = mysqli_fetch_assoc($res)) {
    $amt = $r['amount'];
    if ($r['bill_type'] == 'REFUND') { $amt = -$amt; }
    if ($r['tender_type'] == 'CASH') $cash += $amt;
    if ($r['tender_type'] == 'CARD') $card += $amt;
    if ($r['tender_type'] == 'UPI')  $upi  += $amt;
}

// 3. Sales and GST (MRP is GST-inclusive; GST is worked out per line)
$sales = 0; $gst = 0;
$res = mysqli_query($conn, "SELECT b.bill_type, i.qty, i.mrp, i.discount, i.gst_rate
        FROM bills b JOIN bill_items i ON b.bill_no = i.bill_no
        WHERE b.store_code='$store' AND b.status='C'
        AND b.bill_datetime BETWEEN '$date' AND '$date'");
while ($r = mysqli_fetch_assoc($res)) {
    $line = $r['qty'] * $r['mrp'] - $r['discount'];
    $tax  = round($line - ($line / (1 + $r['gst_rate'] / 100)), 2);
    if ($r['bill_type'] == 'REFUND') { $line = -$line; $tax = -$tax; }
    $sales += $line;
    $gst   += $tax;
}

// 4. Card check: POS card total must agree with the card machine slip (tolerance Rs 1)
$variance = $card - $machine_card_total;
if ($variance > 1) {
    die("Card variance too high: $variance");
}

// 5. Loyalty: 1 point per Rs 100 of bill value, maximum 500 points per bill, sales only
$res = mysqli_query($conn, "SELECT customer_mobile, net_amount FROM bills
        WHERE store_code='$store' AND status='C' AND bill_type='SALE'
        AND customer_mobile <> ''
        AND bill_datetime BETWEEN '$date' AND '$date'");
while ($r = mysqli_fetch_assoc($res)) {
    $pts = floor($r['net_amount'] / 100);
    if ($pts > 500) { $pts = 500; }
    mysqli_query($conn, "UPDATE loyalty SET points = points + $pts
            WHERE customer_mobile='{$r['customer_mobile']}'");
}

// 6. Mark the day as closed
mysqli_query($conn, "INSERT INTO day_close
        (store_code, business_date, closed_by, closed_at, cash_total, card_total, upi_total, machine_card_total, variance)
        VALUES ('$store', '$date', '$user', NOW(), $cash, $card, $upi, $machine_card_total, $variance)");

// 7. Send totals to finance: one row per tender, plus sales (excluding GST) and GST
$rows = array('CASH' => $cash, 'CARD' => $card, 'UPI' => $upi, 'SALES' => $sales - $gst, 'GST' => $gst);
foreach ($rows as $type => $amt) {
    mysqli_query($conn, "INSERT INTO fin_interface (store_code, business_date, gl_type, amount, created_at)
            VALUES ('$store', '$date', '$type', $amt, NOW())");
}

echo "Day closed successfully";
?>
