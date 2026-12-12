import { useEffect, useState } from "react";
import "./App.css";

function App() {
  const [status, setStatus] = useState("Checking backend...");
  const [healthy, setHealthy] = useState(false);

  useEffect(() => {
    fetch(`${import.meta.env.VITE_API_BASE_URL}/health`)
      .then((response) => {
        if (!response.ok) {
          throw new Error("Backend request failed");
        }
        return response.json();
      })
      .then((data) => {
        setStatus(`${data.service}: ${data.status}`);
        setHealthy(true);
      })
      .catch(() => {
        setStatus("Backend connection failed");
        setHealthy(false);
      });
  }, []);

  return (
    <main style={{ padding: "40px", fontFamily: "Arial, sans-serif" }}>
      <h1>ContractMedic</h1>
      <p>Autonomous AI Software Integration Engineer</p>

      <h2>System Status</h2>
      <p style={{ color: healthy ? "green" : "crimson" }}>
        {status}
      </p>
    </main>
  );
}

export default App;