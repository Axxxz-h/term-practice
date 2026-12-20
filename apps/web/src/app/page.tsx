import { AppFrame } from "../features/auth/AppFrame";

export default async function Home() {
  let connected = false;
  try {
    const response = await fetch(`${process.env.API_BASE_URL ?? "http://localhost:8000"}/health`, { cache: "no-store" });
    connected = response.ok && (await response.json()).status === "ok";
  } catch {
    connected = false;
  }
  return <AppFrame connected={connected} />;
}