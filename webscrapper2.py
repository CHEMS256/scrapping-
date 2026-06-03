import requests
from bs4 import BeautifulSoup
import csv
import json
from urllib.parse import urljoin
from datetime import datetime
import logging
import os
import time
from urllib.robotparser import RobotFileParser

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class WebScraper:

    def __init__(self, url, delai=1):
        self.url = url
        self.delai = delai
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                         '(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36'
        }
        self.session = requests.Session()
        self.donnees = []
        self.soup = None
        self.robot_parser = None

    def _init_robot_parser(self):
        """Initialise le parser robots.txt"""
        if self.robot_parser:
            return

        self.robot_parser = RobotFileParser()
        try:
            robots_url = urljoin(self.url, "/robots.txt")
            self.robot_parser.set_url(robots_url)
            self.robot_parser.read()
            logger.info(f"robots.txt chargé depuis : {robots_url}")
        except Exception as e:
            logger.warning(f"Impossible de charger robots.txt : {e}")
            self.robot_parser = None

    def _peut_scraper(self):
        """Vérifie si le scraping est autorisé par robots.txt"""
        if not self.robot_parser:
            return True
        try:
            return self.robot_parser.can_fetch(self.headers['User-Agent'], self.url)
        except:
            return True

    def _get_crawl_delay(self):
        """Récupère le délai recommandé par robots.txt"""
        if not self.robot_parser:
            return self.delai
        try:
            delay = self.robot_parser.crawl_delay(self.headers['User-Agent'])
            return delay if delay else self.delai
        except:
            return self.delai

    def telecharger_page(self):
        if not self.url:
            logger.error("Erreur : Aucune URL fournie !")
            return False

        if self.soup:
            return True

        self._init_robot_parser()

        if not self._peut_scraper():
            logger.error(f"Scraping interdit par robots.txt pour {self.url}")
            return False

        try:
            logger.info(f"Téléchargement de {self.url}...")
            response = self.session.get(self.url, headers=self.headers, timeout=10)
            response.raise_for_status()
            
            self.soup = BeautifulSoup(response.content, 'html.parser')
            logger.info("Page téléchargée avec succès")
            
            # Délai après téléchargement
            time.sleep(self._get_crawl_delay())
            return True
        except Exception as e:
            logger.error(f"Erreur lors du téléchargement : {e}")
            return False

    def extraire_metadata(self):
        if not self.soup: return
        logger.info("Extraction des métadonnées...")
        title = self.soup.find('title')
        if title:
            self.donnees.append({'type': 'title', 'contenu': title.get_text(strip=True), 'url': self.url})

        desc = self.soup.find('meta', attrs={'name': 'description'})
        if desc and desc.get('content'):
            self.donnees.append({'type': 'description', 'contenu': desc.get('content'), 'url': self.url})

    def extraire_texte_general(self):
        if not self.soup: return
        logger.info("Extraction des titres...")
        for heading in self.soup.find_all(['h1', 'h2', 'h3', 'h4']):
            texte = heading.get_text(strip=True)
            if texte:
                self.donnees.append({'type': heading.name, 'contenu': texte, 'url': self.url})

        logger.info("Extraction des paragraphes...")
        for p in self.soup.find_all('p'):
            texte = p.get_text(strip=True)
            if texte and len(texte) > 15:
                self.donnees.append({'type': 'paragraph', 'contenu': texte, 'url': self.url})

        logger.info("Extraction des liens...")
        for lien in self.soup.find_all('a'):
            texte = lien.get_text(strip=True)
            href = lien.get('href', '')
            if texte and href and len(texte) > 2:
                url_complete = urljoin(self.url, href)
                self.donnees.append({
                    'type': 'lien',
                    'contenu': texte,
                    'url': url_complete
                })

    def extraire_images(self):
        if not self.soup: return
        logger.info("Extraction des images...")
        for img in self.soup.find_all('img'):
            src = img.get('src', '')
            alt = img.get('alt', 'Sans description')
            if src:
                url_complete = urljoin(self.url, src)
                self.donnees.append({
                    'type': 'image',
                    'contenu': alt,
                    'url': url_complete
                })

    def extraire_articles(self):
        if not self.soup: return
        logger.info("Extraction des articles...")
        articles = self.soup.find_all(['article', 'div'], 
            class_=lambda x: x and any(c in str(x).lower() 
            for c in ['article', 'post', 'card', 'content', 'quote', 'entry']))
        
        for article in articles:
            titre = article.find(['h1', 'h2', 'h3', 'h4'])
            paragraphe = article.find('p')
            
            if titre or paragraphe:
                self.donnees.append({
                    'type': 'article',
                    'titre': titre.get_text(strip=True) if titre else '',
                    'description': paragraphe.get_text(strip=True) if paragraphe else '',
                    'url': self.url
                })

    def extraire_table(self):
        if not self.soup: return
        logger.info("Extraction des tableaux...")
        for table in self.soup.find_all('table'):
            headers = [th.get_text(strip=True) for th in table.find_all('th')]
            for tr in table.find_all('tr')[1:]:
                tds = tr.find_all('td')
                if len(tds) == len(headers):
                    row = {headers[i]: td.get_text(strip=True) for i, td in enumerate(tds)}
                    row['type'] = 'table_row'          # ← Ajout demandé
                    self.donnees.append(row)

    def scraper_pages_suivantes(self, max_pages=5, selecteur_page_suivante=None):
        """
        Scrape plusieurs pages en suivant la pagination.
        """
        pages_scrapees = 0
        url_courante = self.url

        while pages_scrapees < max_pages:
            logger.info(f"Scraping page {pages_scrapees + 1} : {url_courante}")
            self.url = url_courante
            self.soup = None  # Réinitialiser pour nouvelle page
            
            if not self.telecharger_page():
                break

            self.extraire_metadata()
            self.extraire_texte_general()
            self.extraire_images()
            self.extraire_articles()
            self.extraire_table()

            pages_scrapees += 1

            if pages_scrapees >= max_pages:
                break

            # Trouver le lien de la page suivante
            if selecteur_page_suivante:
                lien_suivant = self.soup.select_one(selecteur_page_suivante)
            else:
                # Tentative automatique (texte courant)
                lien_suivant = self.soup.find('a', text=lambda t: t and any(
                    mot in t.lower() for mot in ['suivant', 'next', 'page suivante', '>']
                ))

            if lien_suivant and lien_suivant.get('href'):
                url_courante = urljoin(self.url, lien_suivant.get('href'))
                time.sleep(self._get_crawl_delay())
            else:
                logger.info("Plus de pages suivantes trouvées.")
                break

        logger.info(f"Scraping multi-pages terminé : {pages_scrapees} pages")

    def extraire_tout(self):
        """Méthode originale pour une seule page"""
        if self.telecharger_page():
            self.extraire_metadata()
            self.extraire_texte_general()
            self.extraire_images()
            self.extraire_articles()
            self.extraire_table()

    def sauvegarder_csv(self):
        if not self.donnees:
            logger.warning(" Aucune donnée à sauvegarder")
            return

        dossier = os.path.join(os.path.expanduser("~"), "Desktop", "Scraping_Results")
        os.makedirs(dossier, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        nom_fichier = f"donnees_{timestamp}.csv"
        chemin_complet = os.path.join(dossier, nom_fichier)

        try:
            all_keys = set()
            for item in self.donnees:
                all_keys.update(item.keys())
            fieldnames = sorted(all_keys)

            with open(chemin_complet, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=';')
                writer.writeheader()
                writer.writerows(self.donnees)

            logger.info(f"{len(self.donnees)} enregistrements sauvegardés dans : {chemin_complet}")
        except Exception as e:
            logger.error(f"Erreur lors de la sauvegarde CSV : {e}")

    def sauvegarder_json(self):
        if not self.donnees:
            return

        dossier = os.path.join(os.path.expanduser("~"), "Desktop", "Scraping_Results")
        os.makedirs(dossier, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        nom_fichier = f"donnees_{timestamp}.json"
        chemin_complet = os.path.join(dossier, nom_fichier)

        try:
            with open(chemin_complet, 'w', encoding='utf-8') as f:
                json.dump(self.donnees, f, ensure_ascii=False, indent=2)
            logger.info(f"Données JSON sauvegardées dans : {chemin_complet}")
        except Exception as e:
            logger.error(f"Erreur lors de la sauvegarde JSON : {e}")

    def afficher_apercu(self):
        if not self.donnees:
            return
        logger.info(f"\nAperçu ({len(self.donnees)} enregistrements) :")
        for i, data in enumerate(self.donnees[:5]):
            logger.info(f"{i+1}. {data}")
        if len(self.donnees) > 5:
            logger.info(f"... et {len(self.donnees) - 5} autres enregistrements")


if __name__ == "__main__":
    URL = ""
    scraper = WebScraper(URL, delai=2)
    
    print("Scraper en cours...")
    
    # Exemple : scraper une seule page
    # scraper.extraire_tout()
    
    # Ou scraper plusieurs pages (recommandé) :
    scraper.scraper_pages_suivantes(max_pages=5, 
                                    selecteur_page_suivante="a[rel='next'], .pagination a:last-child")
    
    scraper.afficher_apercu()
    
    scraper.sauvegarder_csv()
    scraper.sauvegarder_json()
    
    print("\nScraping terminé !")