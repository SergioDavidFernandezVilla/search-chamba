---
name: Chamba
description: Revisión local de vacantes remotas
colors:
  bg: "#f6f7f9"
  paper: "#fff"
  ink: "#191d24"
  sub: "#586373"
  line: "#dfe3e9"
  hot: "#b94119"
  accent: "#ee592a"
  active: "#fff5ee"
  green: "#087452"
  soft: "#eff2f6"
  cta: "#22262d"
  on: "#fff"
  bg-dark: "#111316"
  paper-dark: "#1a1d22"
  ink-dark: "#f0f2f5"
  sub-dark: "#abb4c1"
  line-dark: "#363b44"
  hot-dark: "#ff9975"
  accent-dark: "#ff784b"
  active-dark: "#35251f"
  green-dark: "#62d8a9"
  soft-dark: "#292e35"
  cta-dark: "#f5f5f4"
  on-dark: "#18191a"
typography:
  display: {fontFamily: "Manrope Variable, sans-serif", fontSize: "30px", fontWeight: 800, lineHeight: 1.25, letterSpacing: "-0.04em"}
  headline: {fontFamily: "Manrope Variable, sans-serif", fontSize: "clamp(22px, 2vw, 30px)", fontWeight: 800, lineHeight: 1.23, letterSpacing: "-0.04em"}
  body: {fontFamily: "DM Sans Variable, sans-serif", fontSize: "14px", fontWeight: 400, lineHeight: 1.5}
  reading: {fontFamily: "DM Sans Variable, sans-serif", fontSize: "15px", lineHeight: 1.62}
  label: {fontFamily: "DM Sans Variable, sans-serif", fontSize: "13px"}
rounded:
  control: "8px"
  count: "7px"
  selected: "11px"
  panel: "13px"
spacing:
  small: "8px"
  fields: "12px"
  panels: "20px"
components:
  button-primary: {backgroundColor: "{colors.cta}", textColor: "{colors.on}", rounded: "{rounded.control}", padding: "9px 17px"}
  button-primary-hover: {backgroundColor: "{colors.hot}", textColor: "{colors.paper}"}
  button-secondary: {textColor: "{colors.ink}", rounded: "{rounded.control}", padding: "9px 13px"}
  field: {backgroundColor: "{colors.paper}", rounded: "{rounded.control}", height: "42px"}
  nav: {textColor: "{colors.sub}"}
  count: {backgroundColor: "{colors.line}", rounded: "{rounded.count}", padding: "1px 9px"}
  panel: {backgroundColor: "{colors.paper}", rounded: "{rounded.panel}"}
  selected: {backgroundColor: "{colors.active}", rounded: "{rounded.selected}", padding: "15px 19px"}
---

# Design System: Chamba

## Overview

**Creative North Star: "Cola de revisión"**

La cola combina una lista compacta con una zona de lectura amplia. Las reglas horizontales permiten seguir cada fila desde la empresa hasta el puntaje.

El naranja conecta la fila abierta con la pestaña activa. Los rótulos explican la elegibilidad incluso cuando el color pasa desapercibido.

**Key Characteristics:**
- Cifras alineadas
- Selección cálida sobre fondo frío
- Controles compactos con foco visible

## Colors

El naranja señala el foco, el contorno de la selección y la navegación activa. La terracota da contraste a alertas y enlaces en interacción. El verde indica elegibilidad. Los temas alternan fondo, papel, tinta y líneas con las variantes de sufijo dark.

**The Eligibility Rule.** Cada etiqueta de elegibilidad debe leerse por separado del puntaje.

## Typography

Manrope concentra el peso en títulos y cifras. DM Sans sostiene formularios, metadatos y lectura. Los números tabulares facilitan la comparación. El título de pantalla baja a 25 px en móvil.

## Layout

El contenedor centrado ocupa el 93 % hasta 1420 px. El reparto 36/64 reserva al menos 335 px a la lista, con 20 px entre paneles. Hasta 920 px se alternan detalle y lista. Hasta 600 px se agrupan los filtros en dos columnas con búsqueda y puntaje a todo el ancho.

## Elevation & Depth

Las superficies son planas, sin sombras. Un borde fino separa el papel del fondo. El pie de acciones conserva un fondo opaco mientras se desplaza la lectura.

## Shapes

Los controles comparten esquinas de 8 px y los paneles de 13 px. La selección encierra la fila completa con un borde redondeado de 11 px.

## Components

- Los botones principales invierten el contraste de la superficie y pasan a terracota al apuntarlos. Los secundarios usan un trazo fino.
- Las pestañas activas llevan una línea inferior naranja de 2 px. Los campos tienen 42 px de alto y el foco general lleva un contorno de 3 px.
- El contador compacto acompaña al título. Las filas agrupan empresa, título y metadatos a la izquierda con el puntaje a la derecha.
- Los cambios de fondo, texto y borde duran 160 ms. Se desactivan con la preferencia de movimiento reducido.

## Do's and Don'ts

- Do acompañar la elegibilidad con texto explícito.
- Do mantener la misma jerarquía en ambos temas.
- Don’t usar el puntaje para indicar elegibilidad.
- Don’t sustituir la selección por un cambio de color de texto aislado.
