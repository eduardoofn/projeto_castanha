// Configuração do app mobile.
// Supabase → Project Settings → API:
//   • Project URL           → SUPABASE_URL
//   • anon / public key     → SUPABASE_ANON_KEY
// A chave "anon" é PÚBLICA por natureza (vai para o navegador). Ela só lê o que o
// sql/mobile_api.sql liberou (somente leitura). NUNCA coloque aqui a service_role key.
window.CAJU_CONFIG = {
  SUPABASE_URL: "https://SEU_PROJECT_REF.supabase.co",
  SUPABASE_ANON_KEY: "SUA_ANON_KEY",
};
