FROM node:20-alpine

RUN apk add --no-cache python3 make g++ cairo-dev jpeg-dev pango-dev giflib-dev

WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev

COPY index.js ./

ENV MC_HOST=host.docker.internal
ENV MC_PORT=25565
ENV MC_USER=MinePanelCCTV
ENV MC_VERSION=1.21.1
ENV VIEWER_PORT=3007
ENV VIEW_DISTANCE=4

EXPOSE 3007
CMD ["node", "index.js"]
