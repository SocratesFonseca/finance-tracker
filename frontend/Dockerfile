FROM node:18-alpine
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
ARG REACT_APP_LIVE_API_URL=http://localhost:8000
ENV REACT_APP_LIVE_API_URL=$REACT_APP_LIVE_API_URL
RUN npm run build
RUN npm install -g serve
EXPOSE 5173
CMD ["serve", "-s", "build", "-l", "5173"]
