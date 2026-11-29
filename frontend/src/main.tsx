import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import Cinema from "./modes/Cinema";
import "./styles.css";

const cinema = new URLSearchParams(location.search).has("cinema");

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>{cinema ? <Cinema /> : <App />}</React.StrictMode>
);
