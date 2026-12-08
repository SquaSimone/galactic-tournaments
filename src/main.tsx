import React from "react";
import ReactDOM from "react-dom/client";
import { caricaNomiPubblici } from "./nomi";
import "./index.css";

// I nomi pubblici si caricano prima dell'app: le pagine usano `et()` e `comp()`
// anche nelle costanti di modulo.
caricaNomiPubblici().then(async () => {
  const { default: App } = await import("./App");
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
});
