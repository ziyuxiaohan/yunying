import { createApp } from "vue";
import { createPinia } from "pinia";
import "./styles/tokens.css";
import "./styles/app.css";
import App from "./app/App.vue";
import { router } from "./app/router";

createApp(App).use(createPinia()).use(router).mount("#app");
