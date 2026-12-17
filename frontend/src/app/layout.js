import "./globals.css";
import { AuthProvider } from "@/components/AuthContext";

export const metadata = {
  title: "BuildBack — Surplus Construction Materials",
  description:
    "Buy and sell leftover construction materials within 20 km and calculate real transport savings before buying.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
