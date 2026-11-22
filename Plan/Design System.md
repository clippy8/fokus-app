# Fokus App Design System

## 1. Farben (Color Palette)

*   **Hintergrund (Background & Layout):**
    *   App Background: Sehr helles Grau / Off-White (z.B. `#F8FAFC` oder `#F9FAFB`)
    *   Card / Container Background: Reines Weiß (`#FFFFFF`)
*   **Typografie (Text):**
    *   Primary Text (Titel, Zahlen): Sehr dunkles Grau (z.B. `#111827`)
    *   Secondary Text (Labels, Subtitles): Mittleres Grau (z.B. `#6B7280`)
*   **Signalfarben (für Finanzdaten):**
    *   Positiv / Einnahmen (Revenue): Grün (`#10B981` oder `#059669`)
    *   Negativ / Ausgaben (Spend): Rot (`#EF4444` oder `#DC2626`)
*   **Rahmen (Borders & Divider):**
    *   Borders: Sehr helles Grau (`#E5E7EB` oder `#F3F4F6`)

## 2. Typografie

*   **Schriftart:** Eine moderne, saubere Sans-Serif Schriftart (Empfehlung: `Inter`, `Roboto`, `SF Pro` oder `Outfit`).
*   **Hierarchie:**
    *   Page Title (z.B. "Good Morning, Anika"): 20-24px, Semi-Bold.
    *   Metric Numbers (z.B. "$37,572.09"): 24-32px, Medium bis Semi-Bold.
    *   Widget Titles (z.B. "Spend Activity"): 14-16px, Medium.
    *   Meta Info / Filters: 12-14px, Regular bis Medium, oft in Grau.

## 3. Layout & Struktur

*   **Sidebar (Links):**
    *   Logo oben ("Fokus App" mit Icon).
    *   Navigationspunkte  mit dezentem Hover/Active-State.
    *   Sticky Bottom: Help Center, Settings.

## 4. UI Komponenten

*   **Cards:** Weißer Hintergrund, abgerundete Ecken (`border-radius`), dezenter Schatten (oder nur feiner Rahmen).
*   **Sparklines (in KPI Cards):** Einfache SVG-Liniencharts ohne Achsen in Rot oder Grün, die einen schnellen Trend zeigen.
*   **Area Chart:** Kurven sollten `tension: 0.4` (in Chart.js) haben, damit sie weich fließen. Die Flächen unter der Kurve verwenden Gradienten der Signalfarben.
*   **Badges/Status:** z.B. bei Transaktionen "Success" in Grün.

---
**Hinweis für die Entwicklung:**
Bitte stelle sicher, dass dieses Dokument als "Source of Truth" für das Styling verwendet wird. Das Design muss zwingend diese Farben und Typographie-Regeln befolgen, um den "Fokus App" Look des Referenzdesigns exakt zu treffen.
