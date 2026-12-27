
FROM maven:3.9.9-eclipse-temurin-21 AS build

WORKDIR /workspace

COPY backend ./backend

RUN mvn -f backend/pom.xml -DskipTests clean package

FROM eclipse-temurin:21-jre

WORKDIR /app

COPY --from=build /workspace/backend/target/*.jar app.jar

COPY data /app/data
COPY reports /app/reports

EXPOSE 8080

CMD ["java", "-jar", "app.jar"]
