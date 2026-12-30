import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router";
import { Account } from "./pages/Account";
import { BaristaQueue } from "./pages/Barista";
import { CashierOrders, WalkInOrder } from "./pages/Cashier";
import { ManagerDashboard, TableCodes } from "./pages/Manager";
import { PickupOrder, TableOrder } from "./pages/Order";
import { BaristaStock } from "./pages/Stock";
import { GuestTracking, MemberHistory, MemberOrder } from "./pages/Track";
import { Only, SessionProvider } from "./session";
import { Shell } from "./ui";
import "./styles.css";

function Missing() {
  return (
    <Shell>
      <h1 className="text-4xl font-extrabold">There's no page here</h1>
      <Link className="text-lg text-enamel underline" to="/">Go to the menu</Link>
    </Shell>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <Routes>
          <Route path="/" element={<PickupOrder />} />
          <Route path="/t/:qr" element={<TableOrder />} />
          <Route path="/track/:token" element={<GuestTracking />} />
          <Route path="/login" element={<Account key="login" mode="login" />} />
          <Route path="/register" element={<Account key="register" mode="register" />} />
          <Route path="/orders" element={<Only who="member"><MemberHistory /></Only>} />
          <Route path="/orders/:id" element={<Only who="member"><MemberOrder /></Only>} />
          <Route path="/cashier" element={<Only who="cashier"><CashierOrders /></Only>} />
          <Route path="/cashier/new" element={<Only who="cashier"><WalkInOrder /></Only>} />
          <Route path="/barista" element={<Only who="barista"><BaristaQueue /></Only>} />
          <Route path="/barista/stock" element={<Only who="barista"><BaristaStock /></Only>} />
          <Route path="/manager" element={<Only who="manager"><ManagerDashboard /></Only>} />
          <Route path="/manager/tables" element={<Only who="manager"><TableCodes /></Only>} />
          <Route path="*" element={<Missing />} />
        </Routes>
      </SessionProvider>
    </BrowserRouter>
  </StrictMode>,
);
