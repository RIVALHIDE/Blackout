"use client";

import { useEffect, useState } from "react";

export function ThemePreference() {
  useEffect(() => {
    document.documentElement.dataset.theme = localStorage.getItem("blackout-theme") === "dark" ? "dark" : "paper";
  }, []);
  return null;
}

export function ThemeSelector() {
  const [theme, setTheme] = useState("paper");

  useEffect(() => {
    setTheme(localStorage.getItem("blackout-theme") === "dark" ? "dark" : "paper");
  }, []);

  return <label className="search">Workspace theme
    <select value={theme} onChange={event => {
      const next = event.target.value;
      document.documentElement.dataset.theme = next;
      localStorage.setItem("blackout-theme", next);
      setTheme(next);
    }}>
      <option value="paper">Warm paper</option>
      <option value="dark">Industrial dark</option>
    </select>
  </label>;
}
