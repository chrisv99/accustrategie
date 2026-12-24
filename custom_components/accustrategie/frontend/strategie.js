// Dashboard van Accustrategie, te kiezen bij "Dashboard toevoegen".
// De inhoud komt uit dashboard.yaml van de integratie en werkt dus mee bij.
class AccustrategieDashboard extends HTMLElement {
  static async generate(config, hass) {
    try {
      return await hass.callWS({ type: "accustrategie/dashboard" });
    } catch (fout) {
      return {
        views: [
          {
            title: "Accustrategie",
            cards: [
              {
                type: "markdown",
                content: "Het dashboard van Accustrategie is niet te laden. Controleer of de integratie is geïnstalleerd en ververs de pagina.",
              },
            ],
          },
        ],
      };
    }
  }
}

if (!customElements.get("ll-strategy-dashboard-accustrategie")) {
  customElements.define("ll-strategy-dashboard-accustrategie", AccustrategieDashboard);
  window.customStrategies = window.customStrategies || [];
  window.customStrategies.push({
    type: "accustrategie",
    strategyType: "dashboard",
    name: "Accustrategie",
    description: "Planning, kosten en instellingen van de strategie. Vraagt echarts-card en card-mod.",
    documentationURL: "https://github.com/chrisv99/accustrategie",
  });
}
